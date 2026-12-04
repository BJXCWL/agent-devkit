"""Cross-platform Python entrypoint for agent-devkit (Windows PowerShell / POSIX shells).

Every agent platform (Claude Code, ZCode, Codex, Gemini CLI, Antigravity, DeepSeek Harness) calls
this one script, so no host has to know about Git Bash quirks:
  1. `bash` in PowerShell often resolves to WSL `C:\\Windows\\system32\\bash.exe` instead of Git Bash.
  2. `agent-worker` is a shebang bash script without a `.cmd`/`.ps1` extension, so PowerShell
     cannot execute it directly.

All platforms share the same slot pool, task ledger, duration telemetry and Taste state directory
(`~/.local/state/agent-devkit`, or a pre-existing legacy `claude-devkit`), so sessions on different
hosts cooperate cleanly on the same machine.
"""
from __future__ import annotations

import argparse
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
WORKER_SH = SCRIPTS_DIR / "worker.sh"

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

IMPLEMENT_INSTRUCTION = (
    "测试优先用项目现有入口和单 worker 参数（如 jest --runInBand、vitest run --maxWorkers=1、"
    "playwright test --workers=1）；项目规定了验证脚本的用它。复用本工作树已在运行的开发服务。"
    "交回前自行跑通验收测试；交回严格精简（≤30行）：起止代码版本、改动文件清单（每文件1行）、"
    "自测命令与退出码摘要、剩余风险，勿贴全量源码或长日志。"
)

IMPLEMENT_INSTRUCTION_WITH_GATE = (
    "优先直接打开任务单给出的锚点文件:行号与相关测试，避免整仓宽搜无关目录。"
    "测试优先用单 worker 参数（如 jest --runInBand、vitest run --maxWorkers=1）跑受影响的聚焦单测与 lint 即可，"
    "不要在内部重复跑全量 typecheck / 构建 / 裸跑全量 mvn -am（交回后外层 .devkit-check 自检闸门会在交回版本上跑全量，避免重复耗时）；"
    "项目验证脚本可以跑，在你这里会自动只跑相关测试与改动文件检查（环境变量 DEVKIT_IN_EXECUTOR=1）。"
    "聚焦测试直接同步跑完或等结束通知，不要反复轮询日志唤醒上下文。复用本工作树已在运行的开发服务。"
    "交回严格精简（≤30行）：起止代码版本、改动文件清单（每文件1行）、聚焦自测命令与退出码摘要、剩余风险，勿贴全量源码或长日志。"
)

NON_CODEX_MODEL_PREFIXES = ("claude", "gemini", "kimi", "k2", "k3", "deepseek", "gpt-oss")
VALID_TIERS = {"quick", "default", "deep", "visual", "review", "plan"}


def has_devkit_check(work_dir: str) -> bool:
    env_check = (os.environ.get("DEVKIT_CHECK") or "").strip()
    if env_check == "-":
        return False
    if env_check:
        return True
    cur = Path(work_dir).resolve()
    for p in (cur, *cur.parents):
        chk = p / ".devkit-check"
        if chk.is_file():
            try:
                for ln in chk.read_text(encoding="utf-8", errors="replace").splitlines():
                    s = ln.strip()
                    if s and not s.startswith("#"):
                        return True
            except OSError:
                return False
            return False
    return False


def _enforce_host_dispatch_policy(action: str, executor: str, model: str) -> str:
    """Antigravity (agy) host policy: dispatch to Codex only; forbid Claude and nested agy/Gemini."""
    if current_platform() != "antigravity":
        return executor
    ex = (executor or "").strip().lower()
    if ex and ex not in ("auto", "codex"):
        die(
            f"当前宿主为 Antigravity（agy）：禁止将 {action} 派工给 {executor}（不能派给 Claude 或嵌套 agy/Gemini），只能派给 Codex。",
            2,
        )
    mod = (model or "").strip().lower()
    if mod and mod not in VALID_TIERS:
        head = mod.split("/", 1)[0]
        if mod.startswith(NON_CODEX_MODEL_PREFIXES) or head.startswith(NON_CODEX_MODEL_PREFIXES):
            die(
                f"当前宿主为 Antigravity（agy）：禁止指定非 Codex 模型 `{model}`（不能派给 Claude 或嵌套 agy/Gemini），只能派给 Codex。",
                2,
            )
    return "codex"

EVIDENCE_PREFIX = (
    "你是只读调查员。根据任务打开指定材料。只返回精炼结论、精确文件:行号、复现步骤与证据缺口"
    "（勿贴整段源码或长日志）。未能读取的素材须声明。保持只读。\n"
)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def die(msg: str, code: int = 2) -> None:
    sys.stderr.write(f"{msg}\n")
    sys.exit(code)


def find_git_bash() -> str | None:
    """Find Git Bash on Windows, explicitly avoiding WSL system32/bash.exe."""
    env_override = os.environ.get("DEVKIT_GIT_BASH")
    if env_override and Path(env_override).is_file():
        return str(Path(env_override))

    if os.name != "nt":
        return shutil.which("bash")

    candidates: list[Path] = []
    git_exe = shutil.which("git")
    if git_exe:
        git_path = Path(git_exe).resolve()
        # Typical layouts: <GitRoot>/cmd/git.exe or <GitRoot>/bin/git.exe
        git_root = git_path.parent.parent
        candidates.extend([
            git_root / "bin" / "bash.exe",
            git_root / "usr" / "bin" / "bash.exe",
        ])

    for base in (
        os.environ.get("ProgramFiles"),
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("LOCALAPPDATA"),
    ):
        if base:
            candidates.append(Path(base) / "Git" / "bin" / "bash.exe")
            candidates.append(Path(base) / "Programs" / "Git" / "bin" / "bash.exe")

    for cand in candidates:
        if cand.is_file():
            return str(cand)

    bash_in_path = shutil.which("bash")
    if bash_in_path:
        norm = bash_in_path.lower().replace("/", "\\")
        if "\\system32\\bash.exe" not in norm and "\\windowsapps\\bash.exe" not in norm:
            return bash_in_path
    return None


def find_agent_worker() -> str | None:
    env_override = os.environ.get("DEVKIT_AGENT_WORKER")
    if env_override and Path(env_override).is_file():
        return str(Path(env_override))
    home_bin = Path.home() / ".local" / "bin" / "agent-worker"
    if home_bin.is_file():
        return str(home_bin)
    found = shutil.which("agent-worker")
    if found:
        return found
    return None


def agent_worker_argv() -> list[str]:
    aw = find_agent_worker()
    if not aw:
        die("找不到 agent-worker（检查 ~/.local/bin/agent-worker 或 PATH）。", 127)
    try:
        with open(aw, "rb") as fh:
            head = fh.read(2)
    except OSError:
        head = b""
    if head == b"#!" and os.name == "nt":
        git_bash = find_git_bash()
        if not git_bash:
            die("找不到 Git Bash（已避开 WSL system32\\bash.exe）；请安装 Git for Windows 或设置 DEVKIT_GIT_BASH。", 127)
        return [git_bash, aw]
    return [aw]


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


def read_brief(brief_arg: str | None, brief_file: str | None) -> str:
    if brief_file:
        try:
            text = Path(brief_file).read_text(encoding="utf-8")
        except OSError as exc:
            die(f"无法读取任务单文件 {brief_file}：{exc}", 2)
    elif brief_arg is not None:
        text = brief_arg
    else:
        if sys.stdin.isatty():
            die("请通过标准输入、--brief 或 --brief-file 提供任务单。", 2)
        text = sys.stdin.read()
    text = text.replace("\r\n", "\n").replace("\r", "")
    if not text.strip():
        die("任务单为空。", 2)
    return text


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
    checks = ["git", "python", "claude", "codex", "gemini", "agy", "zcode", "dsh", "kimi", "ocr"]
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        for line in pool.map(_probe_cli, checks):
            print(line)

    git_bash = find_git_bash()
    print(f"git-bash: {git_bash or '未找到（请安装 Git for Windows）'}")

    aw = find_agent_worker()
    print(f"agent-worker: {aw or '未找到'}")

    print(f"查证路线: {evidence_route_label()}")

    route_py = Path.home() / ".local" / "bin" / "agent-worker-route.py"
    if route_py.is_file():
        state_root = os.environ.get("AGENT_WORKER_ROOT") or str(
            Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local" / "state")) / "agent-worker"
        )
        print("执行者状态（agent-worker --models）:")
        proc = subprocess.run(
            [sys.executable, str(route_py), "status", state_root],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        lines = (proc.stdout or proc.stderr or "").splitlines()[:8]
        for ln in lines:
            print(f"  {ln}")

    top = git_toplevel(os.getcwd())
    if top:
        print(f"Git 工作区: 就绪（{top}）")
    else:
        print("Git 工作区: 当前目录非 Git 仓库（只读 evidence 可用；implement 请在目标 Git 工作区内运行）")

    guard_mode = os.environ.get("DEVKIT_GUARD", "enforce")
    print(f"确定性护栏 (guard.py): 就绪（DEVKIT_GUARD={guard_mode}）")
    return 0


def find_agy() -> str | None:
    found = shutil.which("agy")
    if found:
        return found
    local = Path(os.environ.get("LOCALAPPDATA") or "") / "agy" / "bin" / "agy.exe"
    return str(local) if os.environ.get("LOCALAPPDATA") and local.is_file() else None


def evidence_via_agy() -> bool:
    """Use agy (Gemini, multimodal read-only plan mode) for evidence unless we are already inside Antigravity
    (agy-in-agy recursion) or the user pinned the agent-worker --plan route. The agy path is implemented by
    worker.sh, which needs Git Bash on Windows."""
    pref = (os.environ.get("DEVKIT_EVIDENCE") or "auto").strip().lower()
    if pref == "plan" or (pref == "auto" and current_platform() == "antigravity"):
        return False
    if not find_agy() or not WORKER_SH.is_file():
        return False
    return os.name != "nt" or find_git_bash() is not None


def evidence_route_label() -> str:
    if evidence_via_agy():
        return "agy（Gemini 只读计划模式，空交回或 Gemini 冷却时自动改走 agent-worker --plan）"
    if current_platform() == "antigravity":
        return "Antigravity 原生多模态 / research 子代理；worker.py 派工锁定 Codex（禁止派给 Claude 或嵌套 agy）"
    return "agent-worker --plan（只读；装 agy 后自动优先用 agy 看图）"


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


def cmd_implement_or_evidence(action: str, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"worker.py {action}")
    parser.add_argument("--task", default=os.environ.get("DEVKIT_TASK") or "")
    parser.add_argument("--model", default=os.environ.get("DEVKIT_MODEL") or "")
    parser.add_argument("--executor", default=os.environ.get("DEVKIT_EXECUTOR") or "")
    parser.add_argument("--resume", default=os.environ.get("DEVKIT_RESUME") or "")
    parser.add_argument("--agy-model", default=os.environ.get("DEVKIT_AGY_MODEL") or "")
    parser.add_argument("--brief", default=None)
    parser.add_argument("--brief-file", default=None)
    parser.add_argument("--cwd", default=os.getcwd())
    ns = parser.parse_args(argv)

    work_dir = os.path.abspath(ns.cwd)
    top = git_toplevel(work_dir)
    if not top:
        if action == "implement":
            die("请在目标 Git 工作区内运行 implement（或传 --cwd <Git仓库目录>）。", 2)
        repo_dir = work_dir
    else:
        repo_dir = top

    brief = read_brief(ns.brief, ns.brief_file)
    aw = agent_worker_argv()
    effective_executor = _enforce_host_dispatch_policy(action, ns.executor, ns.model)
    task_args: list[str] = []
    if ns.task:
        task_args.extend(["--task", ns.task])
    if effective_executor:
        task_args.extend(["--executor", effective_executor])
    if ns.model:
        task_args.extend(["--model", ns.model])

    env = base_env()
    if ns.task:
        env["DEVKIT_TASK"] = ns.task
    if effective_executor:
        env["DEVKIT_EXECUTOR"] = effective_executor
    if ns.model:
        env["DEVKIT_MODEL"] = ns.model

    if action == "implement":
        # 并行审查：新派默认交回后起独立审查、与自检同时跑（DEVKIT_WITH_REVIEW=0 关；返工轮设 1 才开）
        if ns.resume:
            if os.environ.get("DEVKIT_WITH_REVIEW") == "1":
                task_args.append("--with-review")
            cmd = [
                sys.executable, str(CAPACITY_PY), "implement",
                *aw, *task_args, "--resume", ns.resume, repo_dir, brief,
            ]
        else:
            if os.environ.get("DEVKIT_WITH_REVIEW", "1") != "0":
                task_args.append("--with-review")
            if os.environ.get("DEVKIT_BRIEF_CHECK") != "0":
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import brief_check
                bad = brief_check.problems(brief)
                if bad:
                    die("派工单没过检查（补上再派；确实不适用时设 DEVKIT_BRIEF_CHECK=0）：\n" + "\n".join(f"- {x}" for x in bad), 2)
            instr = IMPLEMENT_INSTRUCTION_WITH_GATE if has_devkit_check(repo_dir) else IMPLEMENT_INSTRUCTION
            full_prompt = f"{instr}\n{brief}"
            cmd = [
                sys.executable, str(CAPACITY_PY), "implement",
                *aw, *task_args, repo_dir, full_prompt,
            ]
        return run_passthru(cmd, cwd=repo_dir, env=env)

    # evidence: agy first (multimodal, read-only) when allowed; worker.sh owns model tiers and the fallback.
    if evidence_via_agy():
        if ns.executor:
            env["DEVKIT_EXECUTOR"] = ns.executor
        if ns.model:
            env["DEVKIT_MODEL"] = ns.model
        if ns.agy_model:
            env["DEVKIT_AGY_MODEL"] = ns.agy_model
        bash = find_git_bash() if os.name == "nt" else (shutil.which("bash") or "bash")
        proc = subprocess.run([bash, str(WORKER_SH), "evidence"], input=brief, text=True,
                              encoding="utf-8", cwd=repo_dir, env=env)
        return proc.returncode

    # otherwise: heterogeneous read-only second opinion via agent-worker --plan (avoids agy-in-agy recursion)
    full_prompt = f"{EVIDENCE_PREFIX}{brief}"
    cmd = [
        sys.executable, str(CAPACITY_PY), "evidence",
        *aw, *task_args, "--plan", repo_dir, full_prompt,
    ]
    return run_passthru(cmd, cwd=repo_dir, env=env)


def _extract_opt(argv: list[str], name: str) -> str:
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return ""


def _inject_host_executor(action: str, argv: list[str]) -> list[str]:
    ex = _extract_opt(argv, "--executor")
    mod = _extract_opt(argv, "--model")
    eff = _enforce_host_dispatch_policy(action, ex, mod)
    if eff and not ex:
        return ["--executor", eff, *argv]
    return argv


def cmd_review(argv: list[str]) -> int:
    aw = agent_worker_argv()
    args = argv if argv else [os.getcwd()]
    args = _inject_host_executor("review", args)
    return run_passthru([*aw, "--review", *args], env=base_env())


def cmd_verdict(argv: list[str]) -> int:
    if len(argv) < 2:
        die("用法: worker.py verdict <任务号> <通过|返工> [说明]", 2)
    aw = agent_worker_argv()
    return run_passthru([*aw, "--verdict", *argv], env=base_env())


def cmd_models() -> int:
    aw = agent_worker_argv()
    return run_passthru([*aw, "--models"], env=base_env())


def cmd_handover(argv: list[str]) -> int:
    if not argv:
        die("用法: worker.py handover [--task T-01] <交接单路径> [工作目录]", 2)
    aw = agent_worker_argv()
    args = _inject_host_executor("handover", argv)
    return run_passthru([*aw, "--handover", *args], env=base_env())


def cmd_aw(argv: list[str]) -> int:
    aw = agent_worker_argv()
    return run_passthru([*aw, *argv], env=base_env())


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(
            "用法: python worker.py <子命令> [参数...]\n"
            "  doctor                                  环境、Git Bash、agent-worker 额度与工作区诊断\n"
            "  status                                  共享名额池、任务账本进度与本目录最近验证记录\n"
            "  ledger <init|add|start|rework|done|fact|stats|capsule|status|clear> ...\n"
            "  clean [--apply]                         清理过期槽位状态与高内存诊断\n"
            "  brief <plan|prototype|demo> ...         生成单文件 HTML 架构/原型交互评审台\n"
            "  verify <命令> [参数...]                  经共享名额池限流运行构建/测试（verify.ps1 直跑）\n"
            "  implement [--task T-01] [--model ...] [--executor ...] [--resume ID] [--brief ...] [--brief-file ...]\n"
            "  evidence  [--task T-01] [--model ...] [--agy-model quick|default|deep|<ID>] [--brief ...] [--brief-file ...]\n"
            "  review [目录] [基线分支] [关注点]        经 agent-worker --review 发起独立审查（按额度交给 Codex 或 Gemini）\n"
            "  verdict <任务号> <通过|返工> [说明]      记录审核结论\n"
            "  models                                  查看 agent-worker 额度与各档模型\n"
            "  handover <交接单> [目录]                 按交接单续做中断任务\n"
            "  aw <agent-worker 原始参数...>            透传调用 agent-worker"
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
    if action in ("implement", "evidence"):
        return cmd_implement_or_evidence(action, rest)
    if action == "review":
        return cmd_review(rest)
    if action == "verdict":
        return cmd_verdict(rest)
    if action == "models":
        return cmd_models()
    if action == "handover":
        return cmd_handover(rest)
    if action == "aw":
        return cmd_aw(rest)
    die(f"未知子命令: {action}（运行 `python worker.py --help` 查看用法）", 2)
    return 2


if __name__ == "__main__":
    sys.exit(main())
