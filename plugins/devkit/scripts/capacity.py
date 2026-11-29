"""Shared, dynamically sized execution slots for all sessions on this Windows machine (Git Bash).

The ceiling comes from the hardware at runtime; each extra job is admitted only while live CPU and
memory readings leave headroom, and only after the previous start has had time to show up in them."""
import ctypes
import hashlib
import json
import msvcrt
import os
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
CPU_LIMIT, MEMORY_LIMIT = 90, 85          # first job: start unless the machine is already saturated
EXTRA_CPU_LIMIT, EXTRA_MEMORY_LIMIT = 75, 80  # each additional job needs this much headroom
CPUS_PER_SLOT, GB_PER_SLOT = 4, 6         # hardware ceiling: min(logical CPUs / 4, RAM GB / 6)
COMFORT_CPU, COMFORT_MEMORY = 50, 65      # load this low at the learned ceiling lets it grow by one
FULL_SLOTS = 1                            # full verifications queue in their own lane, one at a time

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
        if 0 <= cpu <= 100 and 0 <= memory <= 100:
            return {"source": "Windows", "cpu": cpu, "memory": memory}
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


def pressure(data, running=0):
    cpu, memory = (CPU_LIMIT, MEMORY_LIMIT) if running == 0 else (EXTRA_CPU_LIMIT, EXTRA_MEMORY_LIMIT)
    return data.get("cpu", 0) >= cpu or data.get("memory", 0) >= memory


def ceiling():
    override = os.environ.get("DEVKIT_MAX_SLOTS", "")
    if override.isdigit() and int(override) > 0:
        return int(override)
    status = _MemoryStatus()
    status.length = ctypes.sizeof(_MemoryStatus)
    gb = status.total / 2**30 if kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else GB_PER_SLOT
    return max(1, min((os.cpu_count() or 1) // CPUS_PER_SLOT, int(gb // GB_PER_SLOT)))


def ramp_seconds():
    value = os.environ.get("DEVKIT_RAMP_SECONDS", "")
    return float(value) if value.replace(".", "", 1).isdigit() else 15.0


def summary(data):
    if "cpu" in data:
        return f"{data['source']} CPU {data['cpu']}%，内存 {data['memory']}%"
    return f"{data['source']} 主机指标不可用，使用单任务限流"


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
    """Full verifications (slow, whole test suites) get their own lane so they never hold the
    slots that short targeted runs need."""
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


# ---------- status ----------

def description(job, now):
    line = (f"{job['session']} · {job['command']} · PID {job['pid']} · {job['cwd']}"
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
    return max(1, min(hw_cap, state.get("learned_cap", hw_cap)))


def admission_note(root, hw_cap, running, learn=False, others=(), full=False):
    """Decide whether one more job may start in its lane (running = jobs in that lane, others = jobs
    in the other lane). With learn=True (admission lock held) the learned ceiling of the normal lane
    drops to the concurrency that just overloaded the machine and climbs back one step at a time
    while the machine stays comfortably idle at that ceiling. A running full verification takes the
    blame for its own load, so it never lowers the normal ceiling."""
    state = read_json(root / "state.json")
    cap, n = (FULL_SLOTS if full else effective_cap(state, hw_cap)), len(running)
    if n >= cap:
        return (f"全量验证通道已占用 {n}/{cap}" if full else f"名额已满 {n}/{cap}"), None
    total = n + len(others)
    if total and time.time() - state.get("started", 0) < ramp_seconds():
        return "刚启动了任务，等它的负载反映到读数", None
    data = recent(root, state.get("changed", 0))
    busy = pressure(data, total)
    if learn and not full and "cpu" in data:
        learned = cap
        if busy and n > 0 and not others:
            learned = n
        elif not busy and n + 1 >= cap and data["cpu"] < COMFORT_CPU and data["memory"] < COMFORT_MEMORY:
            learned = min(hw_cap, cap + 1)
        if learned != state.get("learned_cap", hw_cap):
            write_json(root / "state.json", {**state, "learned_cap": learned})
    if busy:
        return "主机负载较高：" + summary(data), data
    return None, data


def status(root):
    now = time.time()
    hw_cap = ceiling()
    held, _, running = claim(root, hw_cap)
    release(held)
    held, _, fulls = claim(root, FULL_SLOTS, "full")
    release(held)
    note, data = admission_note(root, hw_cap, running, others=fulls)
    cap = effective_cap(read_json(root / "state.json"), hw_cap)
    head = (f"执行名额 {len(running)}/{cap}（硬件上限 {hw_cap}，按近期负载自调；放行看实时负载）"
            f" · 全量验证通道 {len(fulls)}/{FULL_SLOTS}")
    print(head + " · " + (summary(data) + " · " if data else "") + ("暂缓：" + note if note else "可启动"))
    for kind, jobs in (("运行", running), ("运行·全量", fulls)):
        for job in sorted(jobs, key=lambda j: j.get("started", 0)):
            print(f"{kind} · " + (description(job, now) if "started" in job else "正在派工"))
    for job in waiting_jobs(root):
        print(("等待·全量" if job.get("lane") == "full" else "等待") + " · " + description(job, now))
    proof = read_json(proof_path(root))
    if proof:
        print(f"本目录最近验证 · {proof['command']} · 退出码 {proof['exit']} · {proof['duration']:.1f} 秒"
              f" · {proof['before']} → {proof['after']} · {time.strftime('%F %T', time.localtime(proof['ended']))}")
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

def execute(command, env, slot_data, job):
    stop = []

    def cancel(sig, frame):
        if not stop:
            stop.append(sig)
    sigs = [signal.SIGINT, signal.SIGBREAK, signal.SIGTERM]
    saved = {sig: signal.signal(sig, cancel) for sig in sigs}
    child, tree = None, None
    try:
        child = subprocess.Popen(resolve(command), env=env,
                                 creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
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
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "claude-devkit"
    root.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    if action == "status":
        return status(root)
    command = bounded_command(command) if action == "verify" else command
    cmd_label = label(action, command)

    def verify_result(start, before, code):
        write_json(proof_path(root), {"command": cmd_label, "before": before, "after": revision(),
                   "exit": code, "duration": time.monotonic() - start, "ended": time.time()})
    if action == "verify" and env.get("DEVKIT_ACTIVE_JOB"):
        # Called from inside a running job (e.g. Codex running tests): reuse its slot.
        for _ in range(40):
            for path in [*root.glob("slot-*.json"), *root.glob("full-*.json")]:
                parent = read_json(path)
                if parent.get("id") == env["DEVKIT_ACTIVE_JOB"] and pid_alive(parent.get("owner", 0)):
                    start, before = time.monotonic(), revision()
                    code = subprocess.run(resolve(command), env=env).returncode
                    verify_result(start, before, code)
                    return code
            time.sleep(0.025)
        print("当前调用不在活动任务内；请由外层会话在任务结束后验收。", file=sys.stderr)
        return 75
    wait = os.environ.get("DEVKIT_WAIT_SECONDS", "")
    deadline = time.monotonic() + (float(wait) if wait.replace(".", "", 1).isdigit() else WAIT_SECONDS)
    job_lane = lane(action, command)
    full = job_lane == "full"
    job = {"id": uuid.uuid4().hex, "cwd": str(Path.cwd()), "pid": os.getpid(), "owner": os.getpid(),
           "session": env.get("DEVKIT_SESSION") or f"终端-{os.getppid()}",
           "queued": time.time(), "command": cmd_label, "lane": job_lane}
    ticket = root / f"wait-{job['id']}.json"
    write_json(ticket, job)
    previous = None
    try:
        with (root / "admit.lock").open("a+b") as admit:
            while True:
                slot, slot_path, reason = None, None, None
                if not try_lock(admit):
                    time.sleep(0.2)  # another session is deciding; it holds the lock for one probe at most
                    continue
                try:
                    cap = ceiling()
                    held, _, normals = claim(root, cap)
                    if full:
                        release(held)
                        slot, slot_path, running = claim(root, FULL_SLOTS, "full")
                        others = normals
                    else:
                        slot, slot_path, running = held, _, normals
                        held, _, others = claim(root, FULL_SLOTS, "full")
                        release(held)
                    reason, _ = admission_note(root, cap, running, learn=True, others=others, full=full)
                    if reason is None:
                        now = time.time()
                        write_json(root / "state.json",
                                   {**read_json(root / "state.json"), "started": now, "changed": now})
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
                time.sleep(0.5 if reason.startswith(("名额已满", "全量验证通道")) else 2)
        ticket.unlink(missing_ok=True)
        for key in ("CMAKE_BUILD_PARALLEL_LEVEL", "CTEST_PARALLEL_LEVEL", "CARGO_BUILD_JOBS"):
            env.setdefault(key, "1")
        env["DEVKIT_ACTIVE_JOB"] = job["id"]
        try:
            start = time.monotonic()
            before = revision() if action == "verify" else None
            code = execute(command, env, slot_path.with_suffix(".json"), job)
            if action == "verify":
                verify_result(start, before, code)
            return code
        finally:
            write_json(slot_path.with_suffix(".json"), {})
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
