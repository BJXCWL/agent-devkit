"""UserPromptSubmit hook: route a natural-language request to the matching devkit skill.

Skill descriptions can get truncated when the session's skill listing exceeds its budget,
so auto-triggering by description alone is unreliable. This hook classifies the prompt with
deterministic keyword rules (stdlib only, <10ms) and injects a one-line hint naming the skill.
No match, slash commands and prompts that already name a devkit skill produce no output.
"""
import json
import re
import sys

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


def classify(prompt: str):
    text = (prompt or "").strip()
    if len(text) < 4 or text.startswith("/") or re.search(r"devkit:\w+", text):
        return None
    best = None
    for rank, (skill, label, pats) in enumerate(COMPILED):
        score = sum(w for pat, w in pats if pat.search(text))
        if score and (best is None or score > best[0]):
            best = (score, rank, skill, label)
    return best and (best[2], best[3])


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raw = "" if sys.stdin.isatty() else sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return
    hit = classify(payload.get("prompt") or "")
    if not hit:
        return
    skill, label = hit
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                f"[devkit route] 这条请求像「{label}」：先调用 Skill `devkit:{skill}`，"
                "项目 CLAUDE.md 有「devkit 适配」节的照它的命令和门走。只是提问、闲聊或判断不符时忽略本提示。"
            ),
        }
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
