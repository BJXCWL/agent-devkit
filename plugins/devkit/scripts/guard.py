"""Deterministic effect-boundary guard for devkit tool hooks, shared by every agent platform.

Enforces computational safety rails outside the LLM reasoning loop (<25ms, stdlib-only):
  1. Hard-blocks destructive Git/filesystem commands (outside Bash heredocs and PowerShell
     here-strings) and edits to protected config/credential/key files.
  2. Intercepts unthrottled heavy build/test runs (Maven/Gradle/Cargo/Playwright/frontend build):
     blocks with a copy-pasteable `worker verify ...` command under RAM pressure (>=85% or <4GB
     free), or emits a lightweight reminder when RAM headroom is ample.
  3. `post` phase: emits an anti-context-rot reminder when shell output exceeds 12,000 chars.
  4. Antigravity only: denies writing `.py` files (write tools or shell redirection/copies) and running
     devkit install/sync/build. On hosts with transparent-encryption endpoint software, files an
     Antigravity session writes come out encrypted and every other agent reads ciphertext.

Platform dialects (pick with `--platform`, or let the payload shape decide):
  claude / zcode / codex / dsh   PreToolUse,  stdin {"tool_name","tool_input"}; block = exit 2 + stderr
  gemini                         BeforeTool,  same input shape;               block = exit 2 + stderr
  antigravity                    PreToolUse,  stdin {"toolCall":{"name","args"}}; always JSON
                                 {"decision": "allow"|"deny", "reason"} on stdout

Usage: guard.py [pre|post] [--platform <name>]
Escape hatch: DEVKIT_GUARD=enforce (default) | strict | warn | off
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import sys
from pathlib import Path

HEAVY_MEM_PCT = 85
LOW_AVAIL_GB = 4.0
LARGE_OUTPUT_CHARS = 12000

PLATFORMS = ("claude", "zcode", "codex", "gemini", "antigravity", "dsh")

DESTRUCTIVE_CMD_PATTERNS = [
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^\n;|&]*\breset\s+--hard\b"),
     "禁止无授权执行 `git reset --hard`（会抹掉未提交改动）。请先向用户确认或改用安全备份分支。"),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^\n;|&]*\b(?:checkout\s+--|restore(?:\s+--staged)?)\s+(?:\.|:/|\*)(?:\s|$|[;&|])"),
     "禁止整仓回滚工作区改动（`git checkout -- .` / `git restore .`），以免误删用户或其他会话的修改。"),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^\n;|&]*\bclean\s+-[a-zA-Z]*f"),
     "禁止无授权执行 `git clean -f` 删除未跟踪文件。"),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^\n;|&]*\bpush\b(?![^\n;|&]*--force-with-lease)[^\n;|&]*(?:--force\b|-f\b)"),
     "禁止执行不带 `--force-with-lease` 的 `git push --force`。"),
    (re.compile(r"(?:^|[;&|\n])\s*rm\s+-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\s+(?:/|~|\$HOME|\.\.|[A-Za-z]:[/\\]?(?:\s|$))"),
     "禁止对根目录、主目录或上级目录执行 `rm -rf`。"),
    (re.compile(r"(?:^|[;&|\n])\s*Remove-Item\b[^\n;|&]*-Recurse[^\n;|&]*-Force[^\n;|&]*(?:\\|/|~|\.\.|[A-Za-z]:\\?\s*$)", re.I),
     "禁止对根目录、主目录或上级目录执行 `Remove-Item -Recurse -Force`。"),
]

PROTECTED_FILE_PATTERNS = [
    (re.compile(r"(?:^|/)(\.claude/settings\.json)$", re.I),
     "严禁修改用户全局 `~/.claude/settings.json`。"),
    (re.compile(r"(?:^|/)(\.gemini/antigravity-cli/settings\.json|\.gemini/config/config\.json|\.gemini/settings\.json)$", re.I),
     "禁止直接改写 Gemini / Antigravity 全局配置文件，请通过官方命令或交由用户确认。"),
    (re.compile(r"(?:^|/)(\.codex/config\.toml|\.codex/auth\.json|\.zcode/cli/config\.json|\.dsh/\.credentials\.yaml)$", re.I),
     "禁止直接改写 Codex / ZCode / DeepSeek Harness 的全局配置或凭证文件，请交由用户确认。"),
    (re.compile(r"(?:^|/)(\.env\.(?:prod|production)|id_rsa|id_ed25519|.*credentials\.json)$", re.I),
     "禁止直接改写生产环境变量或私钥/凭证文件，请交由用户人工处理。"),
    (re.compile(r"\.(?:pem|key|pfx|p12)$", re.I),
     "禁止直接改写密钥/证书文件（.pem/.key/.pfx/.p12）。"),
]

HEAVY_BUILD_RE = re.compile(
    r"(?:^|[;&|\n])\s*(?:[A-Z_][A-Z0-9_]*=\S+\s+)*"
    r"(?:"
    r"(?:\./|\.\\)?(?:mvn|mvnw|gradle|gradlew)(?:\.cmd|\.bat)?\s+[^\n;|&]*\b(?:clean|compile|test|package|install|verify|build|check)\b"
    r"|cargo\s+(?:build|test|check|clippy)\b"
    r"|(?:npx\s+|pnpm\s+(?:dlx\s+|exec\s+)?|yarn\s+)?playwright\s+test\b"
    r"|(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:build|test:e2e)\b"
    r")"
)

BYPASS_VERIFY_RE = re.compile(
    r"(?:worker\.(?:sh|py)[\"']?\s+(?:verify|clean|brief|ledger|status|doctor)|verify\.ps1\b)"
)

# Shell tools: Claude/ZCode/Codex `Bash`, Antigravity `run_command`, Gemini CLI `run_shell_command`.
SHELL_TOOLS = {"Bash", "run_command", "run_shell_command", "shell", "local_shell", "exec_command"}
WRITE_TOOLS = {
    "Write", "Edit", "MultiEdit", "NotebookEdit",                                   # Claude / ZCode / Codex
    "write_file", "replace",                                                         # Gemini CLI
    "edit_file", "write_to_file", "replace_file_content", "multi_replace_file_content",  # Antigravity
}


ENCRYPTED_WRITE_REASON = (
    "Antigravity 写出的 Python 文件会被本机加密软件加密，Claude Code、Codex 读到的全是乱码；"
    "devkit 的安装、同步也会把这些密文带进三家插件目录。改 Python 或跑 devkit 安装、同步，请回 Claude Code 或 Codex 会话做。"
)
PY_PATH_RE = re.compile(r"\.pyw?$", re.I)
SHELL_PY_WRITE_RES = (
    re.compile(r">>?\s*['\"]?[^\s'\"|;&<>]+\.pyw?['\"]?(?=\s|$|[;|&)])", re.I),
    re.compile(r"(?:^|[\s;&|(])(?:Set-Content|Add-Content|Out-File|Copy-Item|Move-Item|cp|mv|copy|move|tee)\b"
               r"[^\n;|&]*\.pyw?(?=\s|$|['\";|&)])", re.I),
    re.compile(r"devkit\.py['\"]?\s+(?:install|uninstall|sync|build)\b", re.I),
)


def write_target(args: dict) -> str:
    return str(
        args.get("file_path") or args.get("path") or args.get("Path")
        or args.get("TargetFile") or args.get("notebook_path") or ""
    ).replace("\\", "/")


def deny_encrypted_writes(hook: "Hook") -> None:
    """Antigravity: block anything that would leave an encrypted `.py` behind (see module doc, item 4)."""
    if hook.platform != "antigravity":
        return
    tool, args = extract_tool(hook.payload)
    if tool in WRITE_TOOLS:
        target = write_target(args)
        if PY_PATH_RE.search(target):
            hook.deny(f"{ENCRYPTED_WRITE_REASON}（目标：{target}）")
    elif tool in SHELL_TOOLS:
        scanned = strip_embedded_blocks(command_of(args))
        if any(p.search(scanned) for p in SHELL_PY_WRITE_RES):
            hook.deny(ENCRYPTED_WRITE_REASON)


def strip_embedded_blocks(cmd: str) -> str:
    """Strip Bash heredocs (`<<'EOF'`) and PowerShell here-strings (`@'...'@`, `@"..."@`) so task briefs
    mentioning `git reset --hard` or `mvn test` never false-positive."""
    lines = cmd.splitlines()
    out = []
    bash_marker = None
    bash_strip_tabs = False
    ps_marker = None
    bash_open = re.compile(r"<<(-?)\s*(?:['\"]([^'\"]+)['\"]|([A-Za-z_][A-Za-z0-9_]*))")
    ps_open = re.compile(r"@(['\"])\s*$")
    for line in lines:
        if bash_marker is not None:
            check = line.lstrip("\t") if bash_strip_tabs else line
            if check.strip() == bash_marker:
                bash_marker = None
            continue
        if ps_marker is not None:
            if line.startswith(ps_marker):
                ps_marker = None
            continue
        out.append(line)
        bm = bash_open.search(line)
        if bm:
            bash_strip_tabs = bm.group(1) == "-"
            bash_marker = bm.group(2) or bm.group(3)
            continue
        pm = ps_open.search(line)
        if pm:
            ps_marker = pm.group(1) + "@"
    return "\n".join(out)


# Backwards-compatible name used by older tests and callers.
strip_heredocs = strip_embedded_blocks


def fast_memory_probe():
    """Zero-sleep (<1ms) RAM check on Windows/Linux, honoring DEVKIT_SAMPLE in tests."""
    if os.environ.get("DEVKIT_SAMPLE"):
        try:
            s = json.loads(os.environ["DEVKIT_SAMPLE"])
            return s.get("memory"), s.get("avail_gb")
        except ValueError:
            return None, None
    if os.name == "nt":
        try:
            from ctypes import wintypes

            class _Mem(ctypes.Structure):
                _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
                    (n, ctypes.c_ulonglong)
                    for n in ("total", "avail", "page_total", "page_avail", "virt_total", "virt_avail", "ext")
                ]

            st = _Mem()
            st.length = ctypes.sizeof(_Mem)
            if ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(st)):
                return int(st.load), round(st.avail / 2**30, 1)
        except Exception:
            return None, None
    elif os.path.exists("/proc/meminfo"):
        try:
            info = {}
            with open("/proc/meminfo", encoding="utf-8") as fh:
                for ln in fh:
                    parts = ln.split(":")
                    if len(parts) == 2:
                        info[parts[0].strip()] = int(parts[1].strip().split()[0])
            total = info.get("MemTotal", 0)
            avail = info.get("MemAvailable", 0)
            if total > 0:
                return round(100 * (1 - avail / total)), round(avail / (1024 * 1024), 1)
        except Exception:
            return None, None
    return None, None


class Hook:
    """Speaks one platform's hook dialect."""

    def __init__(self, platform: str, payload: dict):
        self.platform = platform
        self.payload = payload
        self.json_always = platform == "antigravity"

    def allow(self) -> None:
        if self.json_always:
            print(json.dumps({"decision": "allow"}))
        sys.exit(0)

    def deny(self, reason: str) -> None:
        if self.json_always:
            print(json.dumps({"decision": "deny", "reason": f"[devkit guard] {reason}"}, ensure_ascii=False))
            sys.exit(0)
        sys.stderr.write(f"[devkit guard] {reason}\n")
        sys.exit(2)

    def nudge(self, text: str, default_event: str) -> None:
        if self.json_always:
            print(json.dumps({"decision": "allow"}))
            sys.exit(0)
        event = self.payload.get("hook_event_name") or default_event
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, ensure_ascii=False))
        sys.exit(0)


def detect_platform(argv: list[str], payload: dict) -> str:
    for i, arg in enumerate(argv):
        if arg == "--platform" and i + 1 < len(argv):
            return argv[i + 1].strip().lower()
        if arg.startswith("--platform="):
            return arg.split("=", 1)[1].strip().lower()
    env = (os.environ.get("DEVKIT_PLATFORM") or "").strip().lower()
    if env in PLATFORMS:
        return env
    if isinstance(payload.get("toolCall"), dict):
        return "antigravity"
    if (payload.get("hook_event_name") or "") in ("BeforeTool", "AfterTool"):
        return "gemini"
    return "claude"


def extract_tool(payload: dict):
    tc = payload.get("toolCall")
    if isinstance(tc, dict):  # Antigravity
        return tc.get("name") or "", tc.get("args") or {}
    return payload.get("tool_name") or "", payload.get("tool_input") or {}


def command_of(args: dict) -> str:
    raw = args.get("command") or args.get("CommandLine") or args.get("cmd") or ""
    if isinstance(raw, list):  # Codex exec-style argv, e.g. ["bash", "-lc", "mvn test"]
        parts = [str(x) for x in raw]
        if len(parts) >= 3 and parts[-2].lower() in ("-c", "-lc", "-command", "/c"):
            raw = parts[-1]  # the script actually handed to the shell
        else:
            raw = " ".join(parts)
    return str(raw)


def suggested_verify(platform: str, raw_cmd: str) -> str:
    if platform == "claude":
        plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT") or "${CLAUDE_PLUGIN_ROOT}"
        return f'bash "{plugin_root.replace(chr(92), "/")}/scripts/worker.sh" verify {raw_cmd.strip()}'
    worker_py = (Path(__file__).resolve().parent / "worker.py").as_posix()
    return f'python "{worker_py}" verify {raw_cmd.strip()}'


def handle_pre(hook: Hook, mode: str) -> None:
    tool, args = extract_tool(hook.payload)

    if tool in WRITE_TOOLS:
        raw_path = write_target(args)
        for pat, reason in PROTECTED_FILE_PATTERNS:
            if pat.search(raw_path):
                hook.deny(f"{reason}（目标：{raw_path}）")
        hook.allow()

    if tool not in SHELL_TOOLS:
        hook.allow()

    raw_cmd = command_of(args)
    if not raw_cmd.strip():
        hook.allow()
    scanned = strip_embedded_blocks(raw_cmd)

    # 1. Destructive Git / FS commands — always block unless DEVKIT_GUARD=off
    for pat, reason in DESTRUCTIVE_CMD_PATTERNS:
        if pat.search(scanned):
            hook.deny(reason)

    # 2. Unthrottled heavy build/test commands
    if BYPASS_VERIFY_RE.search(scanned) or not HEAVY_BUILD_RE.search(scanned):
        hook.allow()

    mem_pct, avail_gb = fast_memory_probe()
    suggested = suggested_verify(hook.platform, raw_cmd)
    high_pressure = (
        mode == "strict"
        or (mem_pct is not None and mem_pct >= HEAVY_MEM_PCT)
        or (avail_gb is not None and avail_gb < LOW_AVAIL_GB)
    )
    if mode != "warn" and high_pressure:
        pressure_str = (
            f"当前内存占用 {mem_pct}%" + (f"（可用 {avail_gb}GB）" if avail_gb is not None else "")
            if mem_pct is not None
            else "当前处于严格护栏模式"
        )
        hook.deny(
            f"{pressure_str}，已拦截裸跑重度构建/测试以防多会话卡死或触发页面文件抖动。\n"
            f"请改走共享名额池与内存限流执行：\n  {suggested}"
        )

    # Low memory pressure or warn mode: non-blocking gentle nudge
    hook.nudge(
        f"[devkit guard] 检测到裸跑重度构建/测试；多会话并行时建议经共享名额池与编译缓存运行：`{suggested}`",
        "PreToolUse",
    )


def handle_post(hook: Hook) -> None:
    tool, args = extract_tool(hook.payload)
    if tool not in SHELL_TOOLS:
        hook.allow()
    if BYPASS_VERIFY_RE.search(strip_embedded_blocks(command_of(args))):
        hook.allow()
    resp = hook.payload.get("tool_response")
    text = resp if isinstance(resp, str) else json.dumps(resp or "", ensure_ascii=False)
    if len(text) <= LARGE_OUTPUT_CHARS:
        hook.allow()
    hook.nudge(
        f"[devkit anti-rot] 上一条命令输出达 {len(text):,} 字符已进入主会话上下文。"
        "后续长日志或宽范围检索请用 `tail`/`grep`/`Select-Object -Last` 截断过滤；"
        "完成当前切片后建议运行 worker ledger capsule 并清空 / 压缩会话保鲜上下文。",
        "PostToolUse",
    )


def main(argv: list[str] | None = None) -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    positional = [a for i, a in enumerate(argv)
                  if not a.startswith("--") and (i == 0 or argv[i - 1] != "--platform")]
    phase = (positional[0] if positional else "pre").lower()

    raw = "" if sys.stdin.isatty() else sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    hook = Hook(detect_platform(argv, payload), payload)

    in_worker = (os.environ.get("DEVKIT_IN_WORKER") or "").strip().lower() in ("1", "true", "yes", "on")
    mode = (os.environ.get("DEVKIT_GUARD") or "enforce").strip().lower()
    if mode in ("off", "0", "false", "none") or not payload:
        hook.allow()
    if phase != "post":
        deny_encrypted_writes(hook)  # applies inside workers too: the encryption follows the host, not the role
    if in_worker:
        hook.allow()
    if phase == "post":
        handle_post(hook)
    handle_pre(hook, mode)


if __name__ == "__main__":
    main()
