"""Cross-platform Python entrypoint for agent-devkit (Windows PowerShell / POSIX shells).

Every agent platform (Claude Code, ZCode, Codex, Gemini CLI, Antigravity, DeepSeek Harness) calls
this one script, so no host has to know about Git Bash quirks (on Windows, `bash` in PowerShell
often resolves to WSL `C:\\Windows\\system32\\bash.exe` instead of Git Bash).

All platforms share the same local verification slot pool, task ledger, duration telemetry and
Taste state directory (`~/.local/state/agent-devkit`, or a pre-existing legacy `claude-devkit`),
so sessions on different hosts cooperate cleanly on the same machine.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
CAPACITY_PY = SCRIPTS_DIR / "capacity.py"
LEDGER_PY = SCRIPTS_DIR / "ledger.py"
BOARD_PY = SCRIPTS_DIR / "review_board.py"

# (platform, env vars that only that host sets). First match wins.
PLATFORM_ENV = (
    ("antigravity", ("ANTIGRAVITY_CONVERSATION_ID",)),
    ("claude", ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE")),
    ("codex", ("CODEX_THREAD_ID", "CODEX_SANDBOX", "CODEX_MANAGED_BY_NPM")),
    ("zcode", ("ZCODE_SESSION_ID", "ZCODE")),
    ("gemini", ("GEMINI_CLI", "GEMINI_SESSION_ID")),
    ("dsh", ("DSH_HOME", "DSH_SESSION_ID")),
)
SESSION_ENV = ("ANTIGRAVITY_CONVERSATION_ID", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID",
               "ZCODE_SESSION_ID", "GEMINI_SESSION_ID", "DSH_SESSION_ID")


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def die(msg: str, code: int = 2) -> None:
    sys.stderr.write(f"{msg}\n")
    sys.exit(code)


def git_toplevel(cwd: str) -> str | None:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return None
    top = proc.stdout.strip()
    return str(Path(top)) if top else None


def run_passthru(argv: list[str], cwd: str | None = None, env: dict[str, str] | None = None) -> int:
    proc = subprocess.run(argv, cwd=cwd, env=env)
    return proc.returncode


def _installed_bundle_platform() -> str:
    """When invoked from an installed platform bundle (e.g. ~/.gemini/config/plugins/devkit)
    via a child shell or MCP server that strips host env vars, read `.agent-devkit.json`."""
    marker = SCRIPTS_DIR.parent / ".agent-devkit.json"
    if not marker.is_file():
        return ""
    try:
        plat = str(json.loads(marker.read_text(encoding="utf-8")).get("platform") or "").strip().lower()
    except (OSError, ValueError):
        return ""
    return plat if plat in ("antigravity", "gemini") else ""


def current_platform() -> str:
    explicit = (os.environ.get("DEVKIT_PLATFORM") or "").strip().lower()
    if explicit:
        return explicit
    for name, keys in PLATFORM_ENV:
        if any(os.environ.get(k) for k in keys):
            return name
    bundled = _installed_bundle_platform()
    if bundled:
        return bundled
    return "unknown"


def base_env() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    plat = current_platform()
    if plat != "unknown":
        env.setdefault("DEVKIT_PLATFORM", plat)
        env.setdefault("CW_HOST_PLATFORM", plat)
    if not env.get("DEVKIT_SESSION"):
        env["DEVKIT_SESSION"] = next((env[k] for k in SESSION_ENV if env.get(k)), "")
    return env


def _probe_cli(cli: str) -> str:
    found = shutil.which(cli)
    if not found:
        return f"{cli}: 未找到"
    try:
        proc = subprocess.run(
            [found, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        first = (proc.stdout or proc.stderr or "").strip().splitlines()
        ver = first[0] if first else "已找到"
        return f"{cli}: {ver}"
    except Exception:
        return f"{cli}: 已找到（{found}）"


def cmd_doctor() -> int:
    print(f"当前宿主平台: {current_platform()}（DEVKIT_PLATFORM 可显式指定）")
    checks = ["git", "python", "claude", "codex", "gemini", "zcode", "dsh"]
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        for line in pool.map(_probe_cli, checks):
            print(line)

    top = git_toplevel(os.getcwd())
    if top:
        print(f"Git 工作区: 就绪（{top}）")
    else:
        print("Git 工作区: 当前目录非 Git 仓库")

    guard_mode = os.environ.get("DEVKIT_GUARD", "enforce")
    print(f"确定性护栏 (guard.py): 就绪（DEVKIT_GUARD={guard_mode}）")
    return 0


def cmd_status() -> int:
    env = base_env()
    rc = run_passthru([sys.executable, str(CAPACITY_PY), "status"], env=env)
    subprocess.run(
        [sys.executable, str(LEDGER_PY), "status", "--quiet-empty"],
        env=env,
        stderr=subprocess.DEVNULL,
    )
    return rc


def cmd_verify(args: list[str]) -> int:
    if not args:
        die("verify 后需要一个一次性验证命令及其参数。", 2)
    env = base_env()
    # Project verify.ps1 already implements cross-session queuing & RAM limits; run directly.
    if any(a.lower().endswith("verify.ps1") for a in args):
        if args[0].lower().endswith(".ps1"):
            shell = shutil.which("pwsh") or shutil.which("powershell") or "powershell"
            return run_passthru([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", *args], env=env)
        return run_passthru(args, env=env)
    return run_passthru([sys.executable, str(CAPACITY_PY), "verify", *args], env=env)


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(
            "用法: python worker.py <子命令> [参数...]\n"
            "  doctor                                  宿主平台、本地 CLI、护栏与工作区诊断\n"
            "  status                                  本地验证名额池、任务账本进度与本目录最近验证记录\n"
            "  ledger <init|add|start|rework|done|fact|pending|stats|capsule|status|clear> ...\n"
            "  clean [--apply]                         清理过期槽位状态与高内存诊断\n"
            "  brief <plan|prototype|demo> ...         生成单文件 HTML 架构/原型交互评审台\n"
            "  verify <命令> [参数...]                  经共享名额池限流运行构建/测试（verify.ps1 直跑）"
        )
        return 0

    action, rest = args[0], args[1:]
    if action == "doctor":
        return cmd_doctor()
    if action == "status":
        return cmd_status()
    if action == "ledger":
        return run_passthru([sys.executable, str(LEDGER_PY), *rest], env=base_env())
    if action == "clean":
        return run_passthru([sys.executable, str(CAPACITY_PY), "clean", *rest], env=base_env())
    if action == "brief":
        return run_passthru([sys.executable, str(BOARD_PY), *rest], env=base_env())
    if action == "verify":
        return cmd_verify(rest)
    die(f"未知子命令: {action}（运行 `python worker.py --help` 查看用法）", 2)
    return 2


if __name__ == "__main__":
    sys.exit(main())
