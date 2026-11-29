"""Deterministic effect-boundary guard for claude-devkit hooks (PreToolUse / PostToolUse).

Enforces computational safety rails outside the LLM reasoning loop (<25ms, stdlib-only):
  1. Hard-blocks destructive Git/filesystem commands (outside heredoc payloads) and edits to protected files.
  2. Intercepts unthrottled heavy build/test runs (Maven/Gradle/Cargo/Playwright/frontend build):
     blocks with a copy-pasteable `worker.sh verify ...` command under RAM pressure (>=85% or <4GB free),
     or emits a lightweight reminder when RAM headroom is ample.
  3. Emits an anti-context-rot reminder on PostToolUse when Bash output exceeds 12,000 chars.

Escape hatch: DEVKIT_GUARD=enforce (default) | strict | warn | off
"""
import ctypes
import json
import os
import re
import sys

HEAVY_MEM_PCT = 85
LOW_AVAIL_GB = 4.0
LARGE_OUTPUT_CHARS = 12000

DESTRUCTIVE_BASH_PATTERNS = [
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
]

PROTECTED_FILE_PATTERNS = [
    (re.compile(r"(?:^|/)(\.claude/settings\.json)$", re.I),
     "严禁修改用户全局 `~/.claude/settings.json`。"),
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

BYPASS_VERIFY_RE = re.compile(r"(?:worker\.sh[\"']?\s+(?:verify|implement|evidence|clean|brief)|verify\.ps1\b|agent-worker\b)")


def strip_heredocs(cmd: str) -> str:
    """Strip heredoc bodies so task briefs mentioning `git reset --hard` or `mvn test` never false-positive."""
    lines = cmd.splitlines()
    out = []
    end_marker = None
    strip_tabs = False
    heredoc_open = re.compile(r"<<(-?)\s*(?:['\"]([^'\"]+)['\"]|([A-Za-z_][A-Za-z0-9_]*))")
    for line in lines:
        if end_marker is not None:
            check = line.lstrip("\t") if strip_tabs else line
            if check.strip() == end_marker:
                end_marker = None
            continue
        out.append(line)
        m = heredoc_open.search(line)
        if m:
            strip_tabs = (m.group(1) == "-")
            end_marker = m.group(2) or m.group(3)
    return "\n".join(out)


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


def block(msg: str) -> None:
    sys.stderr.write(f"[devkit guard] {msg}\n")
    sys.exit(2)


def handle_pre(payload: dict, mode: str) -> None:
    tool = payload.get("tool_name") or ""
    inp = payload.get("tool_input") or {}

    if tool in ("Write", "Edit", "MultiEdit"):
        raw_path = (inp.get("file_path") or inp.get("path") or "").replace("\\", "/")
        for pat, reason in PROTECTED_FILE_PATTERNS:
            if pat.search(raw_path):
                block(f"{reason}（目标：{raw_path}）")
        return

    if tool != "Bash":
        return

    raw_cmd = inp.get("command") or ""
    if not raw_cmd.strip():
        return
    scanned = strip_heredocs(raw_cmd)

    # 1. Destructive Git / FS commands — always block unless DEVKIT_GUARD=off
    for pat, reason in DESTRUCTIVE_BASH_PATTERNS:
        if pat.search(scanned):
            block(reason)

    # 2. Unthrottled heavy build/test commands
    if BYPASS_VERIFY_RE.search(scanned):
        return
    if not HEAVY_BUILD_RE.search(scanned):
        return

    mem_pct, avail_gb = fast_memory_probe()
    plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT") or "${CLAUDE_PLUGIN_ROOT}"
    plugin_root_posix = plugin_root.replace("\\", "/")
    suggested = f'bash "{plugin_root_posix}/scripts/worker.sh" verify {raw_cmd.strip()}'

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
        block(
            f"{pressure_str}，已拦截裸跑重度构建/测试以防多会话卡死或触发页面文件抖动。\n"
            f"请改走共享名额池与内存限流执行：\n  {suggested}"
        )

    # Low memory pressure or warn mode: non-blocking gentle nudge
    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": (
                "[devkit guard] 检测到裸跑重度构建/测试；多会话并行时建议经共享名额池与编译缓存运行："
                f"`{suggested}`"
            ),
        }
    }
    print(json.dumps(out, ensure_ascii=False))


def handle_post(payload: dict) -> None:
    if (payload.get("tool_name") or "") != "Bash":
        return
    inp = payload.get("tool_input") or {}
    cmd = inp.get("command") or ""
    if BYPASS_VERIFY_RE.search(strip_heredocs(cmd)):
        return
    resp = payload.get("tool_response")
    text = resp if isinstance(resp, str) else json.dumps(resp or "", ensure_ascii=False)
    if len(text) > LARGE_OUTPUT_CHARS:
        out = {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": (
                    f"[devkit anti-rot] 上一条命令输出达 {len(text):,} 字符已进入主会话上下文。"
                    "后续大范围检索或长日志请外包给 `worker.sh evidence` 或用 `tail`/`grep` 截断；"
                    "完成当前切片后建议运行 `worker.sh ledger capsule` 并 `/clear` 保鲜上下文。"
                ),
            }
        }
        print(json.dumps(out, ensure_ascii=False))


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    mode = (os.environ.get("DEVKIT_GUARD") or "enforce").strip().lower()
    if mode in ("off", "0", "false", "none"):
        return
    phase = (sys.argv[1] if len(sys.argv) > 1 else "pre").lower()
    raw = "" if sys.stdin.isatty() else sys.stdin.read()
    if not raw.strip():
        return
    try:
        payload = json.loads(raw)
    except ValueError:
        return
    if phase == "pre":
        handle_pre(payload, mode)
    elif phase == "post":
        handle_post(payload)


if __name__ == "__main__":
    main()
