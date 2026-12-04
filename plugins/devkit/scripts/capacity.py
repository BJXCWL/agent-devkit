"""Shared, dynamically sized execution slots for all sessions on this Windows machine (Git Bash).

The ceiling comes from the hardware at runtime; each extra job is admitted only while live CPU and
memory readings leave headroom, and only after the previous start has had time to show up in them."""
import ctypes
import hashlib
import json
import msvcrt
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from ctypes import wintypes
from pathlib import Path

CACHE_SECONDS = 20
WAIT_SECONDS = 120
CPU_LIMIT, MEMORY_LIMIT = 90, 85          # first local build: start unless the machine is already saturated
EXTRA_CPU_LIMIT, EXTRA_MEMORY_LIMIT = 75, 80  # each additional local build needs this much headroom
REMOTE_CPU_LIMIT, REMOTE_MEMORY_LIMIT = 98, 96  # remote LLM calls use minimal local CPU/RAM
MIN_AVAIL_GB = 1.5                        # first local build needs at least this much free RAM to avoid pagefile thrash
EXTRA_MIN_AVAIL_GB = 2.5                  # additional local builds need extra RAM headroom
FULL_MIN_AVAIL_GB = 3.0                   # full suites / E2E need more RAM headroom
REMOTE_MIN_AVAIL_GB = 0.6                 # remote API calls only pause near OOM
IMPLEMENT_MIN_AVAIL_GB = 4.0              # a coding dispatch also runs builds and the self-check locally: one more needs this much free RAM
IMPLEMENT_WAIT_SECONDS = 1800             # coding dispatches wait for RAM to free up instead of giving up after WAIT_SECONDS
CPUS_PER_SLOT, GB_PER_SLOT = 4, 6         # hardware ceiling: min(logical CPUs / 4, RAM GB / 6)
COMFORT_CPU, COMFORT_MEMORY = 50, 75      # load this low lets learned ceiling grow (75% on 32GB still leaves 8GB free)
COMFORT_AVAIL_GB = 6.0                    # ample free RAM also counts as comfortable headroom
LEARNED_CAP_DECAY_SECONDS = 1800          # auto-recover learned_cap back to hw_cap after 30 min idle/calm
FULL_SLOTS = 1                            # full verifications queue in their own lane, one at a time
REMOTE_RAMP_SECONDS = 2.0                 # remote calls don't spike local load; short ramp keeps multi-session snappy
LOW_AVAIL_WARN_GB = 4.0                   # show top memory consumers in status when free RAM drops below this
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
IDLE_PRIORITY_CLASS = 0x00000040
NORMAL_PRIORITY_CLASS = 0x00000020

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


# ---------- host sampling (no child process: each spawn costs 1-3 s on this machine) ----------

class _MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (name, ctypes.c_ulonglong) for name in
        ("total", "avail", "page_total", "page_avail", "virt_total", "virt_avail", "ext")]


def _system_times():
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        raise OSError(ctypes.get_last_error(), "GetSystemTimes")
    value = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime
    return value(idle), value(kernel) + value(user)  # kernel time already includes idle


def sample():
    if os.environ.get("DEVKIT_SAMPLE"):  # tests: fixed reading instead of the live machine
        return json.loads(os.environ["DEVKIT_SAMPLE"])
    try:
        idle, total = _system_times()
        time.sleep(0.25)
        end_idle, end = _system_times()
        cpu = round(100 * (1 - (end_idle - idle) / max(1, end - total)))
        status = _MemoryStatus()
        status.length = ctypes.sizeof(_MemoryStatus)
        if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx")
        memory = int(status.load)
        avail_gb = round(status.avail / 2**30, 1)
        if 0 <= cpu <= 100 and 0 <= memory <= 100:
            return {"source": "Windows", "cpu": cpu, "memory": memory, "avail_gb": avail_gb}
    except (OSError, ValueError, AttributeError):
        pass
    return {"source": "Windows"}


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        json.dump(data, tmp, ensure_ascii=False)
    for attempt in range(20):  # a reader may hold the target open for a moment
        try:
            os.replace(tmp.name, path)
            return
        except PermissionError:
            time.sleep(0.05)
    os.unlink(tmp.name)


def recent(root, changed=0):
    # Call with the admission lock held, so waiting sessions share one probe.
    # A reading taken before the last job start or release no longer describes the machine.
    cache = root / "pressure.json"
    data = read_json(cache)
    try:
        if 0 <= time.time() - data["time"] < CACHE_SECONDS and data["time"] > changed:
            return data
    except (KeyError, TypeError):
        pass
    data = {**sample(), "time": time.time()}
    write_json(cache, data)
    return data


def pressure(data, running=0, lane_kind="normal"):
    if lane_kind == "remote":
        if data.get("cpu", 0) >= REMOTE_CPU_LIMIT or data.get("memory", 0) >= REMOTE_MEMORY_LIMIT:
            return True
        return "avail_gb" in data and data["avail_gb"] < REMOTE_MIN_AVAIL_GB
    cpu, memory = (CPU_LIMIT, MEMORY_LIMIT) if running == 0 else (EXTRA_CPU_LIMIT, EXTRA_MEMORY_LIMIT)
    if data.get("cpu", 0) >= cpu or data.get("memory", 0) >= memory:
        return True
    if "avail_gb" in data:
        override = os.environ.get("DEVKIT_MIN_AVAIL_GB", "")
        if override.replace(".", "", 1).isdigit():
            min_gb = float(override)
        elif lane_kind == "full":
            min_gb = FULL_MIN_AVAIL_GB
        else:
            min_gb = MIN_AVAIL_GB if running == 0 else EXTRA_MIN_AVAIL_GB
        if data["avail_gb"] < min_gb:
            return True
    return False


def implement_ceiling(hw_cap):
    override = os.environ.get("DEVKIT_IMPLEMENT_SLOTS", "")
    if override.isdigit() and int(override) > 0:
        return int(override)
    return hw_cap


def implement_min_gb():
    override = os.environ.get("DEVKIT_IMPLEMENT_MIN_AVAIL_GB", "")
    return float(override) if override.replace(".", "", 1).isdigit() else IMPLEMENT_MIN_AVAIL_GB


def remote_ceiling(hw_cap):
    override = os.environ.get("DEVKIT_REMOTE_SLOTS", "")
    if override.isdigit() and int(override) > 0:
        return int(override)
    return max(4, hw_cap * 2)


def elastic_jobs(running_local=0, full=False):
    """Give a solo local build multiple cores so it finishes fast; step down smoothly when concurrent."""
    override = os.environ.get("DEVKIT_BUILD_JOBS", "")
    if override.isdigit() and int(override) > 0:
        return int(override)
    cpus = os.cpu_count() or 2
    if running_local >= 2:
        return 1
    if running_local == 1:
        return max(1, min(2, cpus // 6))
    # Solo build: use up to 6 threads on 16T+ hosts (leave headroom for foreground IDE & agent sessions)
    return max(2, min(6, cpus // 3)) if not full else max(2, min(6, cpus // 3))


def priority_flag(lane_kind):
    """Lower local compile/test priority so foreground IDE, browser, and agent sessions stay responsive."""
    if lane_kind == "remote":
        return 0
    pref = os.environ.get("DEVKIT_PRIORITY", "below_normal").strip().lower()
    if pref == "normal":
        return NORMAL_PRIORITY_CLASS
    if pref == "idle":
        return IDLE_PRIORITY_CLASS
    return BELOW_NORMAL_PRIORITY_CLASS


def ceiling():
    override = os.environ.get("DEVKIT_MAX_SLOTS", "")
    if override.isdigit() and int(override) > 0:
        return int(override)
    status = _MemoryStatus()
    status.length = ctypes.sizeof(_MemoryStatus)
    gb = status.total / 2**30 if kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else GB_PER_SLOT
    return max(1, min((os.cpu_count() or 1) // CPUS_PER_SLOT, int(gb // GB_PER_SLOT)))


def ramp_seconds(lane_kind="normal"):
    value = os.environ.get("DEVKIT_RAMP_SECONDS", "")
    if value.replace(".", "", 1).isdigit():
        return float(value)
    return REMOTE_RAMP_SECONDS if lane_kind == "remote" else 15.0


def summary(data):
    if "cpu" in data:
        avail = f"（可用 {data['avail_gb']} GB）" if "avail_gb" in data else ""
        return f"{data['source']} CPU {data['cpu']}%，内存 {data['memory']}%{avail}"
    return f"{data['source']} 主机指标不可用，使用单任务限流"


# ---------- shared worktree build cache & resident memory guardrails ----------

def git_common_dir(cwd=None):
    """Return (common_dir, is_linked_worktree) or (None, False) if not in a git repo."""
    try:
        out = subprocess.run(
            ["git", "--no-optional-locks", "rev-parse", "--git-common-dir", "--git-dir"],
            cwd=cwd, capture_output=True, timeout=10, check=True, encoding="utf-8", errors="replace",
        ).stdout.splitlines()
        if len(out) >= 2:
            base = Path(cwd or Path.cwd())
            common = (base / out[0].strip()).resolve()
            current = (base / out[1].strip()).resolve()
            return common, common != current
    except (OSError, subprocess.SubprocessError):
        pass
    return None, False


def devkit_dir(base, override=None):
    """State/cache dir shared by every agent platform: explicit override, else `agent-devkit`; a pre-existing
    legacy `claude-devkit` dir keeps being used so sessions on older installs share the same slot pool."""
    if override:
        return Path(override)
    base = Path(base)
    if not (base / "agent-devkit").exists() and (base / "claude-devkit").is_dir():
        return base / "claude-devkit"
    return base / "agent-devkit"


def shared_cache_env(env, cwd=None):
    """Inject multi-process-safe shared build/package cache dirs per main git repo (across worktrees).
    Never overwrites explicit user/project env vars. Disable with DEVKIT_SHARED_CACHE=0."""
    if env.get("DEVKIT_SHARED_CACHE", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    cache_home = devkit_dir(Path(env.get("XDG_CACHE_HOME") or Path.home() / ".cache"), env.get("DEVKIT_CACHE_DIR"))
    common, _ = git_common_dir(cwd)
    if common is None:
        return None
    repo_key = hashlib.sha256(os.fsencode(str(common).lower())).hexdigest()[:12]
    repo_cache = cache_home / "repos" / repo_key
    global_cache = cache_home / "shared"
    try:
        repo_cache.mkdir(parents=True, exist_ok=True)
        global_cache.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    # Per-repo build caches (safe for concurrent processes via internal locks)
    env.setdefault("CARGO_TARGET_DIR", str(repo_cache / "cargo-target"))
    env.setdefault("GOCACHE", str(repo_cache / "go-build"))
    # Cross-repo shared compiler & package caches
    env.setdefault("CCACHE_DIR", str(global_cache / "ccache"))
    env.setdefault("SCCACHE_DIR", str(global_cache / "sccache"))
    env.setdefault("UV_CACHE_DIR", str(global_cache / "uv"))
    env.setdefault("PIP_CACHE_DIR", str(global_cache / "pip"))
    env.setdefault("RUFF_CACHE_DIR", str(global_cache / "ruff"))
    env.setdefault("npm_config_cache", str(global_cache / "npm"))
    env.setdefault("YARN_CACHE_FOLDER", str(global_cache / "yarn"))
    return repo_cache


def apply_memory_caps(env, full=False):
    """Set soft heap caps on Node and JVM tools and avoid lingering Gradle daemons unless user overrides."""
    node_mem = env.get("DEVKIT_NODE_MEM_MB") or ("4096" if full else "3072")
    node_opts = env.get("NODE_OPTIONS", "")
    if "--max-old-space-size" not in node_opts and node_mem.isdigit():
        env["NODE_OPTIONS"] = f"{node_opts} --max-old-space-size={node_mem}".strip()
    jvm_mem = env.get("DEVKIT_JVM_MEM_MB") or ("3072" if full else "2048")
    if jvm_mem.isdigit():
        for var in ("MAVEN_OPTS", "GRADLE_OPTS"):
            cur = env.get(var, "")
            if "-Xmx" not in cur:
                cur = f"{cur} -Xmx{jvm_mem}m -XX:+UseG1GC".strip()
            if var == "GRADLE_OPTS" and "org.gradle.daemon" not in cur:
                cur = f"{cur} -Dorg.gradle.daemon=false".strip()
            env[var] = cur


def top_memory_groups(limit=5):
    """Aggregate resident memory (MB) by process name via lightweight tasklist (no PowerShell spawn)."""
    try:
        out = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, timeout=8, check=True, encoding="mbcs", errors="replace",
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    import csv
    totals, counts = {}, {}
    for row in csv.reader(out.splitlines()):
        if len(row) < 5:
            continue
        name = row[0].removesuffix(".exe").removesuffix(".EXE")
        kb_digits = "".join(ch for ch in row[4] if ch.isdigit())
        if not kb_digits:
            continue
        mb = int(kb_digits) / 1024.0
        totals[name] = totals.get(name, 0.0) + mb
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    return [(name, round(mb), counts[name]) for name, mb in ranked[:limit] if mb >= 100]


def clean(root, apply=False):
    """Inspect or clean stale devkit state files/locks and report top resident memory consumers."""
    stale_files = []
    for path in [*root.glob("wait-*.json"), *root.glob("slot-*.json"),
                 *root.glob("full-*.json"), *root.glob("remote-*.json")]:
        job = read_json(path)
        if not job or not pid_alive(job.get("owner", 0)):
            stale_files.append(path)
    for cache_name in ("pressure.json", "agy-models.txt"):
        p = root / cache_name
        if p.exists():
            stale_files.append(p)
    if apply:
        removed = 0
        for p in stale_files:
            try:
                p.unlink(missing_ok=True)
                removed += 1
            except OSError:
                pass
        print(f"已清理过期状态/缓存文件：{removed} 个（状态目录 {root}）")
    else:
        print(f"可清理过期状态/缓存文件：{len(stale_files)} 个（加 --apply 执行清理）")
    data = sample()
    print("当前主机负载：" + summary(data))
    groups = top_memory_groups(6)
    if groups:
        parts = [f"{name} {mb / 1024:.1f}GB({cnt})" if mb >= 1024 else f"{name} {mb}MB({cnt})"
                 for name, mb, cnt in groups]
        print("常驻内存 Top：" + " · ".join(parts))
        if "avail_gb" in data and data["avail_gb"] < LOW_AVAIL_WARN_GB:
            print("建议：剩余内存偏低，优先关闭闲置 dev server / 多余终端会话或浏览器标签，再跑全量编译测试。")
    return 0


# ---------- test-runner defaults ----------

def _tool(arg):
    name = Path(arg).name.lower()
    for ext in (".cmd", ".exe", ".bat", ".ps1"):
        if name.endswith(ext):
            return name[: -len(ext)]
    return name


def bounded_command(command):
    """Add defaults only to known test runners. Preserve explicit options."""
    args = list(command)
    pos = 0
    launcher = _tool(args[0])
    if launcher == "npx" and len(args) > 1 and not args[1].startswith("-"):
        pos = 1
    elif launcher in ("pnpm", "yarn") and args[1:2] == ["exec"] and len(args) > 2:
        pos = 2
    name = _tool(args[pos])
    tail = args[pos + 1:]
    if name == "jest":
        flags, default = ["--maxWorkers", "--runInBand", "-w", "-i"], "--runInBand"
    elif name == "vitest" and (not tail or tail[0] == "run"):
        flags, default = ["--maxWorkers", "--max-workers"], "--maxWorkers=1"
        if not tail:
            args.append("run")
    elif name == "playwright" and tail[:1] == ["test"]:
        flags, default = ["--workers", "-j"], "--workers=1"
    else:
        return args
    end = args.index("--", pos + 1) if "--" in tail else len(args)
    for arg in args[pos + 1:end]:
        if arg.split("=", 1)[0] in flags or any(
            len(flag) == 2 and arg.startswith(flag) and arg[2:].isdigit() for flag in flags
        ):
            return args
    args.insert(end, default)
    return args


# ---------- lanes ----------

def _verify_tokens(command):
    """The verify.ps1 call inside a command, also when wrapped in `bash -c "..."`: [script, args...]."""
    tokens = list(command)
    if _tool(tokens[0]) in ("sh", "bash", "zsh", "cmd") and len(tokens) > 2 \
            and tokens[1].lower() in ("-c", "-lc", "/c"):
        try:
            tokens = shlex.split(tokens[2].replace("\\", "/"))
        except ValueError:
            return None
    start = next((i for i, t in enumerate(tokens) if t.lower().endswith("verify.ps1")), None)
    if start is None:
        return None
    end = next((i for i in range(start, len(tokens)) if tokens[i] in ("&&", "||", ";", "|", ">", "2>&1")),
               len(tokens))
    return tokens[start:end]


def _plan_level(command):
    """verify.ps1 changed decides full vs targeted from the diff; ask it with -PlanOnly."""
    call = _verify_tokens(command)
    if not call:
        return None
    try:
        out = subprocess.run(resolve(["pwsh", "-NoProfile", "-File", *call, "-PlanOnly"]),
                             capture_output=True, timeout=60,
                             encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return "full" if "级别 = 全量" in out.stdout + out.stderr else "normal"


def lane(action, command):
    """Separate remote LLM calls (IO-bound), local builds/tests (CPU/RAM-bound), and full suites."""
    if action in ("implement", "evidence"):
        return "remote"
    if action != "verify":
        return "normal"
    words = " ".join(command).lower().replace('"', " ").replace("'", " ").split()
    if "-full" in words or "--full" in words:
        return "full"
    if "-fast" in words or "-planonly" in words:
        return "normal"
    # Project .ai/verify.ps1: fe / be without -Fast run whole suites; changed picks from the diff.
    script = next((i for i, word in enumerate(words) if word.endswith("verify.ps1")), None)
    target = words[script + 1] if script is not None and script + 1 < len(words) else ""
    if target in ("fe", "frontend", "be", "backend"):
        return "full"
    if target == "changed":
        return _plan_level(command) or "normal"
    return "normal"


# ---------- locks, processes ----------

def try_lock(handle):
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def unlock(handle):
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    except OSError:
        pass


def pid_alive(pid):
    handle = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # access denied: exists, owned by someone else
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        kernel32.CloseHandle(handle)


class _JobLimits(ctypes.Structure):
    _fields_ = [("per_process_time", ctypes.c_int64), ("per_job_time", ctypes.c_int64),
                ("flags", wintypes.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
                ("active", wintypes.DWORD), ("affinity", ctypes.c_size_t),
                ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _JobExtended(ctypes.Structure):
    _fields_ = [("basic", _JobLimits), ("io", ctypes.c_ulonglong * 6),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]


kernel32.CreateJobObjectW.restype = wintypes.HANDLE
kernel32.OpenProcess.restype = wintypes.HANDLE


def kill_tree_job(child):
    """Job object closing kills every descendant that did not break away (like a POSIX process group)."""
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _JobExtended()
    info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    if not kernel32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(int(child._handle))):
        kernel32.CloseHandle(job)
        return None
    return job


def resolve(command):
    # CreateProcess only appends .exe; npm shims are .cmd files.
    found = shutil.which(command[0])
    return [found or command[0], *command[1:]]


# ---------- queue priority ----------
# A project file `.devkit-priority` (nearest one walking up from the job's directory) lists
# `<名称> = <正则>` lines; a job whose directory, git branch or DEVKIT_TASK matches one is high priority.
# While a high-priority job waits, normal jobs of the same resource group (remote / local) yield to it.
# DEVKIT_QUEUE_PRIORITY=high|normal overrides the file for one dispatch.
PRIORITY_FILE = ".devkit-priority"


def _git_branch(cwd):
    for d in [cwd, *cwd.parents]:
        dot = d / ".git"
        try:
            if dot.is_file():
                text = dot.read_text(encoding="utf-8", errors="replace").strip()
                gitdir = Path(text.split(":", 1)[1].strip()) if text.startswith("gitdir:") else None
                head = (gitdir / "HEAD") if gitdir else None
            elif dot.is_dir():
                head = dot / "HEAD"
            else:
                continue
            ref = head.read_text(encoding="utf-8", errors="replace").strip() if head else ""
            return ref.rsplit("/", 1)[-1] if ref.startswith("ref:") else ""
        except OSError:
            return ""
    return ""


def priority_rules(cwd):
    for d in [cwd, *cwd.parents]:
        path = d / PRIORITY_FILE
        if not path.is_file():
            continue
        rules = []
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, pattern = (part.strip() for part in line.split("=", 1))
            try:
                rules.append((name, re.compile(pattern, re.I)))
            except re.error as error:
                print(f"{path} 规则「{name}」正则无效，已跳过：{error}", file=sys.stderr)
        return rules
    return []


def job_priority(env, cwd):
    """(1, 名称) for a high-priority job, (0, "") otherwise."""
    explicit = (env.get("DEVKIT_QUEUE_PRIORITY") or "").strip().lower()
    if explicit in ("high", "1", "top"):
        return 1, "指定"
    if explicit in ("normal", "0", "low"):
        return 0, ""
    text = " ".join([str(cwd).replace("\\", "/"), _git_branch(cwd), env.get("DEVKIT_TASK") or ""])
    for name, pattern in priority_rules(cwd):
        if pattern.search(text):
            return 1, name
    return 0, ""


def _group(lane_kind):
    return "remote" if lane_kind == "remote" else "local"


def yield_note(root, job):
    """Reason to hold back a normal job while a higher-priority one waits in the same resource group."""
    if job.get("priority", 0) > 0:
        return None
    ahead = [other for other in waiting_jobs(root)
             if other.get("id") != job["id"] and other.get("priority", 0) > job.get("priority", 0)
             and _group(other.get("lane", "normal")) == _group(job.get("lane", "normal"))]
    if not ahead:
        return None
    names = "、".join(sorted({other.get("priority_label") or "优先" for other in ahead}))
    return f"让行：{names}任务优先，{len(ahead)} 个在等"


# ---------- status ----------

def description(job, now):
    mark = f" · 优先（{job['priority_label']}）" if job.get("priority", 0) > 0 else ""
    line = (f"{job['session']} · {job['command']}{mark} · PID {job['pid']} · {job['cwd']}"
            f" · 排队 {max(0, int(job.get('started', now) - job['queued']))} 秒")
    if "started" in job:
        line += f" · 运行 {max(0, int(now - job['started']))} 秒"
    return line


def waiting_jobs(root):
    jobs = []
    for path in root.glob("wait-*.json"):
        job = read_json(path)
        if job and pid_alive(job.get("owner", 0)):
            jobs.append(job)
        else:
            path.unlink(missing_ok=True)
    return sorted(jobs, key=lambda job: job["queued"])


def proof_path(root):
    key = hashlib.sha256(os.fsencode(Path.cwd())).hexdigest()
    return root / ("verify-" + key + ".json")


def revision():
    # One git call: branch.oid header plus change entries.
    try:
        out = subprocess.run(["git", "--no-optional-locks", "status", "--porcelain=v2", "--branch",
                              "--untracked-files=normal"], capture_output=True, timeout=20,
                             check=True, encoding="utf-8", errors="replace").stdout
    except (OSError, subprocess.SubprocessError):
        return "版本未知"
    lines = out.splitlines()
    oid = next((l.split()[2] for l in lines if l.startswith("# branch.oid ")), "")
    if not oid or oid == "(initial)":
        return "版本未知"
    return oid + ("（含未提交改动）" if any(not l.startswith("#") for l in lines) else "")


def slot_number(path):
    return int(path.stem.split("-", 1)[1])


def claim(root, cap, prefix="slot"):
    """Return (held lock handle or None, slot path, jobs running in other slots of this lane)."""
    running, held, held_path = [], None, None
    numbers = sorted(set(range(cap)) | {slot_number(p) for p in root.glob(f"{prefix}-*.lock")})
    for number in numbers:
        path = root / f"{prefix}-{number}.lock"
        handle = path.open("a+b")
        if try_lock(handle):
            if held is None and number < cap:
                held, held_path = handle, path
            else:
                unlock(handle)
                handle.close()
        else:
            handle.close()
            running.append(read_json(path.with_suffix(".json")))
    return held, held_path, running


def release(handle):
    if handle is not None:
        unlock(handle)
        handle.close()


def effective_cap(state, hw_cap):
    learned = state.get("learned_cap", hw_cap)
    if learned < hw_cap:
        stamp = state.get("learned_at") or state.get("changed") or 0
        if stamp and (time.time() - float(stamp)) >= LEARNED_CAP_DECAY_SECONDS:
            return hw_cap
    return max(1, min(hw_cap, learned))


def admission_note(root, hw_cap, running, learn=False, others=(), full=False, remote=False, implement=False):
    """Decide whether one more job may start in its lane.
    - remote lane (implement/evidence): IO-bound, isolated from local compile/test throttling.
      Coding dispatches (implement) also run builds and the self-check here, so they are capped at the
      hardware ceiling and another one starts only while IMPLEMENT_MIN_AVAIL_GB of RAM is free.
    - normal lane (targeted verify): dynamic learned ceiling + anti-pagefile-thrash RAM guard.
    - full lane (full suites/E2E): isolated single slot so it never blocks short runs or lowers normal cap."""
    state = read_json(root / "state.json")
    lane_kind = "remote" if remote else ("full" if full else "normal")
    if remote:
        cap = remote_ceiling(hw_cap)
    elif full:
        cap = FULL_SLOTS
    else:
        cap = effective_cap(state, hw_cap)
    n = len(running)
    if n >= cap:
        if remote:
            return f"远程派工通道已占用 {n}/{cap}", None
        return (f"全量验证通道已占用 {n}/{cap}" if full else f"名额已满 {n}/{cap}"), None
    writers = [j for j in running if j.get("command") == "agent-worker"] if implement else []
    if implement and len(writers) >= implement_ceiling(hw_cap):
        return f"写代码任务已占用 {len(writers)}/{implement_ceiling(hw_cap)}", None
    total = n + len(others)
    started_key = "remote_started" if remote else "started"
    if total and time.time() - state.get(started_key, 0) < ramp_seconds(lane_kind):
        return "刚启动了任务，等它的负载反映到读数", None
    data = recent(root, state.get("changed", 0))
    busy = pressure(data, total, lane_kind=lane_kind)
    if learn and not full and not remote and "cpu" in data:
        learned = cap
        comfortable = (
            data["cpu"] < COMFORT_CPU
            and (data["memory"] < COMFORT_MEMORY or data.get("avail_gb", 0) >= COMFORT_AVAIL_GB)
        )
        if busy and n > 0 and not others:
            learned = n
        elif not busy and comfortable and (n + 1 >= cap or (n == 0 and cap < hw_cap)):
            learned = min(hw_cap, cap + 1)
        if learned != state.get("learned_cap", hw_cap):
            write_json(root / "state.json", {**state, "learned_cap": learned, "learned_at": time.time()})
    if busy:
        return "主机负载较高：" + summary(data), data
    if writers and "avail_gb" in data and data["avail_gb"] < implement_min_gb():
        return (f"可用内存 {data['avail_gb']} GB，已有 {len(writers)} 个写代码任务在跑，"
                f"再开一个至少要 {implement_min_gb():g} GB（交回后还要在本机跑自检）"), data
    return None, data


def status(root):
    now = time.time()
    hw_cap = ceiling()
    rem_cap = remote_ceiling(hw_cap)
    held, _, running = claim(root, hw_cap)
    release(held)
    held, _, fulls = claim(root, FULL_SLOTS, "full")
    release(held)
    held, _, remotes = claim(root, rem_cap, "remote")
    release(held)
    note, data = admission_note(root, hw_cap, running, others=fulls)
    cap = effective_cap(read_json(root / "state.json"), hw_cap)
    jobs_now = elastic_jobs(len(running) + len(fulls))
    head = (f"执行名额 {len(running)}/{cap}（硬件上限 {hw_cap}，弹性配核 {jobs_now}）"
            f" · 全量验证通道 {len(fulls)}/{FULL_SLOTS} · 远程派工通道 {len(remotes)}/{rem_cap}")
    print(head + " · " + (summary(data) + " · " if data else "") + ("暂缓：" + note if note else "可启动"))
    for kind, jobs in (("运行", running), ("运行·全量", fulls), ("运行·远程", remotes)):
        for job in sorted(jobs, key=lambda j: j.get("started", 0)):
            print(f"{kind} · " + (description(job, now) if "started" in job else "正在派工"))
    for job in waiting_jobs(root):
        prefix = "等待·全量" if job.get("lane") == "full" else ("等待·远程" if job.get("lane") == "remote" else "等待")
        print(prefix + " · " + description(job, now))
    proof = read_json(proof_path(root))
    if proof:
        print(f"本目录最近验证 · {proof['command']} · 退出码 {proof['exit']} · {proof['duration']:.1f} 秒"
              f" · {proof['before']} → {proof['after']} · {time.strftime('%F %T', time.localtime(proof['ended']))}")
    _, linked_wt = git_common_dir()
    if linked_wt and os.environ.get("DEVKIT_SHARED_CACHE", "1") not in ("0", "false", "no", "off"):
        print("Worktree 共享缓存 · 已启用（Cargo / Go / npm / uv / pip / ccache 跨 worktree 共享）")
    if data and "avail_gb" in data and data["avail_gb"] < LOW_AVAIL_WARN_GB:
        groups = top_memory_groups(5)
        if groups:
            parts = [f"{name} {mb / 1024:.1f}GB({cnt})" if mb >= 1024 else f"{name} {mb}MB({cnt})"
                     for name, mb, cnt in groups]
            print("内存紧张 Top · " + " · ".join(parts) + "（可用 worker.sh clean 排查）")
    return 0


def label(action, command):
    if action == "evidence":
        return "只读调查"
    if action == "implement":
        return "agent-worker"
    # Shell programs may embed prompts and environment assignments; show the entry point.
    if _tool(command[0]) in ("sh", "bash", "zsh", "pwsh", "powershell", "cmd") and len(command) > 1 \
            and command[1].lower() in ("-c", "-lc", "/c", "-command"):
        return shlex.join(command[:2]) + " […]"
    return shlex.join(command)


# ---------- run ----------

def execute(command, env, slot_data, job, lane_kind="normal"):
    stop = []

    def cancel(sig, frame):
        if not stop:
            stop.append(sig)
    sigs = [signal.SIGINT, signal.SIGBREAK, signal.SIGTERM]
    saved = {sig: signal.signal(sig, cancel) for sig in sigs}
    child, tree = None, None
    try:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | priority_flag(lane_kind)
        child = subprocess.Popen(resolve(command), env=env, creationflags=flags)
        tree = kill_tree_job(child)
        job["pid"] = child.pid
        write_json(slot_data, job)
        while not stop:
            try:
                return child.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                continue
        return 128 + int(signal.SIGINT if stop[0] == signal.SIGBREAK else stop[0])
    finally:
        try:
            if tree:
                kernel32.CloseHandle(wintypes.HANDLE(tree))  # kills remaining descendants
            if child is not None and child.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)],
                               capture_output=True, timeout=10)
            if child is not None:
                child.wait(10)
        finally:
            for sig, handler in saved.items():
                signal.signal(sig, handler)


def run(action, command):
    root = devkit_dir(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"), os.environ.get("DEVKIT_STATE_DIR"))
    root.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    if action == "status":
        return status(root)
    if action == "clean":
        return clean(root, apply="--apply" in command)
    command = bounded_command(command) if action == "verify" else command
    cmd_label = label(action, command)

    def record_task_span(started_wall, queue_wait, code):
        task_id = (env.get("DEVKIT_TASK") or "").strip()
        if not task_id:
            return
        try:
            import importlib.util
            ledger_file = Path(__file__).with_name("ledger.py")
            if not ledger_file.exists():
                return
            spec = importlib.util.spec_from_file_location("devkit_ledger", ledger_file)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.record_span(
                cwd=Path.cwd(),
                task_id=task_id,
                phase=action,
                started_ts=started_wall,
                ended_ts=time.time(),
                queue_sec=queue_wait,
                exit_code=code,
                is_resume=bool((env.get("DEVKIT_RESUME") or "").strip()),
                executor=(env.get("DEVKIT_EXECUTOR") or "").strip(),
                model=(env.get("DEVKIT_MODEL") or env.get("DEVKIT_AGY_MODEL") or "").strip(),
            )
        except Exception:
            pass

    def verify_result(start, before, code):
        write_json(proof_path(root), {"command": cmd_label, "before": before, "after": revision(),
                   "exit": code, "duration": time.monotonic() - start, "ended": time.time()})
    if action == "verify" and env.get("DEVKIT_ACTIVE_JOB"):
        # Called from inside a running local slot: reuse its slot directly (avoid self-deadlock).
        # Called from inside a remote slot (e.g. Codex running tests): verify parent exists, then
        # fall through to the local build lane so concurrent remote workers still queue on local builds.
        active_id = env["DEVKIT_ACTIVE_JOB"]
        parent_kind = None
        for _ in range(40):
            for path in [*root.glob("slot-*.json"), *root.glob("full-*.json")]:
                parent = read_json(path)
                if parent.get("id") == active_id and pid_alive(parent.get("owner", 0)):
                    parent_kind = "local"
                    break
            if parent_kind:
                break
            for path in root.glob("remote-*.json"):
                parent = read_json(path)
                if parent.get("id") == active_id and pid_alive(parent.get("owner", 0)):
                    parent_kind = "remote"
                    break
            if parent_kind:
                break
            time.sleep(0.025)
        if parent_kind == "local":
            start, started_wall, before = time.monotonic(), time.time(), revision()
            code = subprocess.run(resolve(command), env=env).returncode
            verify_result(start, before, code)
            record_task_span(started_wall, 0.0, code)
            return code
        if parent_kind is None:
            print("当前调用不在活动任务内；请由外层会话在任务结束后验收。", file=sys.stderr)
            return 75
    wait = os.environ.get("DEVKIT_WAIT_SECONDS", "")
    default_wait = IMPLEMENT_WAIT_SECONDS if action == "implement" else WAIT_SECONDS
    deadline = time.monotonic() + (float(wait) if wait.replace(".", "", 1).isdigit() else default_wait)
    job_lane = lane(action, command)
    full = job_lane == "full"
    remote = job_lane == "remote"
    job = {"id": uuid.uuid4().hex, "cwd": str(Path.cwd()), "pid": os.getpid(), "owner": os.getpid(),
           "session": env.get("DEVKIT_SESSION") or f"终端-{os.getppid()}",
           "queued": time.time(), "command": cmd_label, "lane": job_lane}
    job["priority"], job["priority_label"] = job_priority(env, Path.cwd())
    ticket = root / f"wait-{job['id']}.json"
    write_json(ticket, job)
    previous = None
    active_local_others = 0
    try:
        with (root / "admit.lock").open("a+b") as admit:
            while True:
                slot, slot_path, reason = None, None, None
                if not try_lock(admit):
                    time.sleep(0.2)  # another session is deciding; it holds the lock for one probe at most
                    continue
                try:
                    cap = ceiling()
                    reason = yield_note(root, job)
                    if reason:
                        pass
                    elif remote:
                        slot, slot_path, running = claim(root, remote_ceiling(cap), "remote")
                        others = ()
                        reason, _ = admission_note(root, cap, running, learn=False, others=others, remote=True,
                                                   implement=action == "implement")
                    else:
                        held, held_path, normals = claim(root, cap)
                        if full:
                            release(held)
                            slot, slot_path, running = claim(root, FULL_SLOTS, "full")
                            others = normals
                        else:
                            slot, slot_path, running = held, held_path, normals
                            held, _, others = claim(root, FULL_SLOTS, "full")
                            release(held)
                        active_local_others = len(running) + len(others)
                        reason, _ = admission_note(root, cap, running, learn=True, others=others, full=full)
                    if reason is None:
                        now = time.time()
                        st = read_json(root / "state.json")
                        if remote:
                            write_json(root / "state.json", {**st, "remote_started": now})
                        else:
                            write_json(root / "state.json", {**st, "started": now, "changed": now})
                        job["started"] = now
                        write_json(slot_path.with_suffix(".json"), job)
                    else:
                        release(slot)
                finally:
                    unlock(admit)
                if reason is None:
                    break
                if reason != previous:
                    print("等待：" + reason, file=sys.stderr, flush=True)
                    previous = reason
                if time.monotonic() >= deadline:
                    print("本轮未启动。名额或主机负载恢复后可重新派工。", file=sys.stderr)
                    return 75
                time.sleep(0.5 if reason.startswith(("名额已满", "全量验证通道", "远程派工通道", "写代码任务已占用", "让行")) else 2)
        ticket.unlink(missing_ok=True)
        if not remote:
            jobs_str = str(elastic_jobs(active_local_others, full=full))
            for key in ("CMAKE_BUILD_PARALLEL_LEVEL", "CTEST_PARALLEL_LEVEL", "CARGO_BUILD_JOBS", "RAYON_NUM_THREADS"):
                env.setdefault(key, jobs_str)
            apply_memory_caps(env, full=full)
            shared_cache_env(env)
        env["DEVKIT_ACTIVE_JOB"] = job["id"]
        try:
            start = time.monotonic()
            started_wall = job.get("started") or time.time()
            queue_wait = max(0.0, started_wall - (job.get("queued") or started_wall))
            before = revision() if action == "verify" else None
            code = execute(command, env, slot_path.with_suffix(".json"), job, lane_kind=job_lane)
            if action == "verify":
                verify_result(start, before, code)
            record_task_span(started_wall, queue_wait, code)
            return code
        finally:
            write_json(slot_path.with_suffix(".json"), {})
            if not remote:
                with (root / "admit.lock").open("a+b") as admit:
                    for _ in range(100):
                        if try_lock(admit):
                            break
                        time.sleep(0.05)
                    state = read_json(root / "state.json")
                    write_json(root / "state.json", {**state, "changed": time.time()})
                    unlock(admit)
            release(slot)
    finally:
        ticket.unlink(missing_ok=True)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(run(sys.argv[1], sys.argv[2:]))
    except KeyboardInterrupt:
        sys.exit(130)
    except OSError as error:
        print(f"启动失败：{error}", file=sys.stderr)
        sys.exit(1)
