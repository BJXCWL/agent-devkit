"""Prompt-routing hook: route a natural-language request to the matching devkit skill.

One script serves every supported agent platform. Skill descriptions can get truncated when a
session's skill listing exceeds its budget, so auto-triggering by description alone is
unreliable. This hook classifies the prompt with deterministic keyword rules (stdlib only,
<10ms) and injects a one-line hint naming the skill.

Platform dialects (pick with `--platform`, or let the payload shape decide):
  claude / zcode   UserPromptSubmit, stdin {"prompt"}, skill referenced as `devkit:<name>`
  codex / dsh      UserPromptSubmit, stdin {"prompt"}, skill referenced as `devkit-<name>`
  gemini           BeforeAgent,      stdin {"prompt"}, skill referenced as `devkit-<name>`
  antigravity      PreInvocation,    stdin {"lastUserInput", "invocationNum"}, JSON always on stdout

No match, slash commands and prompts that already name a devkit skill produce no hint
(an empty `{}` for Antigravity, nothing for the others). Escape hatch: DEVKIT_ROUTE=off.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

# (skill, label, [(pattern, weight)]). Order is the tie-break priority.
RULES = [
    ("debug", "排查缺陷", [
        (r"报错|bug|缺陷|异常|崩溃|闪退|偶现|复现|根因|排查|定位(问题|原因)?|不生效|没生效|500\b|stack ?trace|traceback|error|exception", 2),
        (r"修复|修一下|修好|为什么.{0,12}(不|没|失败|报|错)|跑不起来|失败了|挂了|不对", 1),
    ]),
    ("review", "代码审查", [
        (r"审查|代码审|评审代码|review|code ?review|\bCR\b|看看?(下|一下)?(这次|当前|分支)?的?改动", 2),
    ]),
    ("uiux", "界面设计", [
        (r"设计稿|视觉|UI|UX|样式|配色|布局|交互稿|原型图?|暗色|深色模式|响应式|移动端适配|设计系统|组件库", 2),
        (r"页面设计|界面|美化|好看", 1),
    ]),
    ("diagram", "画图", [
        (r"架构图|拓扑图|部署图|流程图|泳道图|示意图|C4 ?(图|模型)|画(一|个|张|幅)?.{0,10}图|可编辑.{0,6}图|diagram", 2),
    ]),
    ("architect", "技术方案", [
        (r"技术方案|架构|选型|ADR|权衡|拆分模块|服务拆分|迁移(方案|策略)|回滚策略|数据模型|接口契约", 2),
        (r"方案|设计一下", 1),
    ]),
    ("discover", "需求澄清", [
        (r"需求(调研|澄清|分析|梳理|规格)|验收标准|PRD|规格说明|用户旅程|边界和", 2),
        (r"调研|想做|想加|需求", 1),
    ]),
    ("dev", "开发实现", [
        (r"实现|开发|重构|新增|加(个|一个|上)?.{0,6}(功能|接口|字段|按钮|页面|参数|校验)|添加.{0,10}(功能|接口|字段)|写(个|一个)?(接口|脚本|功能|模块)", 2),
        (r"改成|改为|改一下|补(上|齐)|接入|支持", 1),
    ]),
    ("test", "测试验证", [
        (r"单测|单元测试|集成测试|e2e|端到端|playwright|测试用例|覆盖率", 2),
        (r"测试|测通|验收|回归", 1),
    ]),
]
COMPILED = [(skill, label, [(re.compile(p, re.I), w) for p, w in pats]) for skill, label, pats in RULES]

PLATFORMS = ("claude", "zcode", "codex", "gemini", "antigravity", "dsh")
# Claude-plugin hosts namespace skills as `<plugin>:<skill>`; everyone else installs flat `devkit-<skill>`.
NAMESPACED = {"claude", "zcode"}
DEFAULT_EVENT = {"gemini": "BeforeAgent"}


def classify(prompt: str):
    text = (prompt or "").strip()
    if len(text) < 4 or text.startswith("/") or re.search(r"devkit[-:]\w+", text, re.I):
        return None
    best = None
    for rank, (skill, label, pats) in enumerate(COMPILED):
        score = sum(w for pat, w in pats if pat.search(text))
        if score and (best is None or score > best[0]):
            best = (score, rank, skill, label)
    return best and (best[2], best[3])


def detect_platform(argv: list[str], payload: dict) -> str:
    for i, arg in enumerate(argv):
        if arg == "--platform" and i + 1 < len(argv):
            return argv[i + 1].strip().lower()
        if arg.startswith("--platform="):
            return arg.split("=", 1)[1].strip().lower()
    env = (os.environ.get("DEVKIT_PLATFORM") or "").strip().lower()
    if env in PLATFORMS:
        return env
    if "lastUserInput" in payload or "invocationNum" in payload:
        return "antigravity"
    if (payload.get("hook_event_name") or "") == "BeforeAgent":
        return "gemini"
    return "claude"


def skill_ref(platform: str, skill: str) -> str:
    return f"devkit:{skill}" if platform in NAMESPACED else f"devkit-{skill}"


def hint(platform: str, skill: str, label: str) -> str:
    verb = "先调用 Skill" if platform in NAMESPACED else "请先读取并遵循技能"
    return (
        f"[devkit route] 这条请求像「{label}」：{verb} `{skill_ref(platform, skill)}`，"
        "先按项目 CLAUDE.md / AGENTS.md 的「devkit 适配」执行。需求或续做先查 ledger pending，核对场景覆盖和已有能力。只是提问、闲聊或判断不符时忽略本提示。"
    )


def render(platform: str, payload: dict, msg: str | None) -> str:
    if platform == "antigravity":
        if not msg:
            return "{}"
        return json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}, ensure_ascii=False)
    if not msg:
        return ""
    event = payload.get("hook_event_name") or DEFAULT_EVENT.get(platform, "UserPromptSubmit")
    return json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": msg}}, ensure_ascii=False)


def _to_int(val) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def _already_routed_antigravity(conv_id: str, user_text: str) -> bool:
    """Deduplicate Antigravity PreInvocation re-fires across tool-loop turns for the same user prompt."""
    if not conv_id or not user_text:
        return False
    if (os.environ.get("DEVKIT_ROUTE_DEDUP") or "on").strip().lower() in ("off", "0", "false", "none"):
        return False
    cache_path = Path(tempfile.gettempdir()) / "devkit-route-seen.json"
    digest = hashlib.sha256(user_text.strip().encode("utf-8", errors="replace")).hexdigest()[:16]
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    if data.get(conv_id) == digest:
        return True
    data[conv_id] = digest
    if len(data) > 64:
        for old_k in list(data.keys())[:-64]:
            data.pop(old_k, None)
    try:
        tmp = cache_path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, cache_path)
    except OSError:
        pass
    return False


def main(argv: list[str] | None = None) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    raw = "" if sys.stdin.isatty() else sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    platform = detect_platform(argv, payload)

    msg = None
    in_worker = (os.environ.get("DEVKIT_IN_WORKER") or "").strip().lower() in ("1", "true", "yes", "on")
    off = in_worker or (os.environ.get("DEVKIT_ROUTE") or "on").strip().lower() in ("off", "0", "false", "none")
    inv_num = next(
        (n for k in ("invocationNum", "invocation_num", "stepNum", "turnStep")
         if (n := _to_int(payload.get(k))) is not None),
        None,
    )
    # Antigravity re-fires PreInvocation on every tool-loop step; only hint on the first one
    # AND deduplicate by (conversationId, lastUserInput) in case the host omits or resets invocationNum.
    first_invocation = not (inv_num is not None and inv_num > 1)
    user_text = payload.get("lastUserInput") or payload.get("prompt") or ""
    if not off and first_invocation:
        conv_id = str(
            payload.get("conversationId")
            or payload.get("conversation_id")
            or (os.environ.get("ANTIGRAVITY_CONVERSATION_ID") if platform == "antigravity" else "")
            or ""
        ).strip()
        hit = classify(user_text)
        if hit and not (platform == "antigravity" and _already_routed_antigravity(conv_id, user_text)):
            msg = hint(platform, *hit)

    out = render(platform, payload, msg)
    if out:
        print(out)


if __name__ == "__main__":
    main()
