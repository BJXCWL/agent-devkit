"""Anti-Context-Rot Task Ledger & Duration Telemetry for agent-devkit.

Maintains a cross-worktree, cross-`/clear` state machine with dual persistence AND
per-task timing telemetry for benchmarking & optimizing completion times of similar tasks:
  1. Canonical locked JSON state in `${XDG_STATE_HOME:-~/.local/state}/agent-devkit/ledgers/<repo-hash>.json`
  2. Human-readable live mirror at `<worktree>/.devkit/tasks.md`, automatically added to
     `git rev-parse --git-path info/exclude` so `git status` and read-only fingerprints stay clean.
  3. Cross-feature persistent benchmark log at `${XDG_STATE_HOME:-~/.local/state}/agent-devkit/task-metrics.jsonl`
     (`DEVKIT_STATE_DIR` overrides; a pre-existing legacy `claude-devkit` dir keeps being used)
     for P50/P90 duration, First-Pass Yield (FPY), queue wait, and rework overhead analysis by task kind.

CLI (invoked via `bash worker.sh ledger ...`):
  ledger init "<goal>" [--spec <path>] [--plan <path>] [--reset]
  ledger add <id> "<title>" [--kind <kind>] [--files "<paths>"] [--verify "<cmd>"] [--deps "T-01"] [--parallel]
  ledger start <id> [--kind <kind>] [--worktree "<path>"] [--session "<sid>"]
  ledger rework <id> "<reason>" [--session "<sid>"]
  ledger done <id> [--session "<sid>"] [--verdict "通过"] [--executor <who>] [--model <m>] [--note "<summary>"]
  ledger fact "<repo invariant or pitfall>"
  ledger pending [list --all | add | resolve | check]  (see pending --help)
  ledger stats [--kind <kind>] [--all-repos] [--json]
  ledger capsule
  ledger status [--quiet-empty]
  ledger clear
"""
import argparse
import contextlib
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MAX_CAPSULE_LINES = 25
CODIFY_REWORK_THRESHOLD = 2
VALID_KINDS = ("backend", "frontend", "uiux", "bugfix", "test", "refactor", "arch", "config")


def devkit_state_dir() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "state"
    # Shared by every agent platform; a pre-existing legacy `claude-devkit` dir keeps being used.
    if os.environ.get("DEVKIT_STATE_DIR"):
        d = Path(os.environ["DEVKIT_STATE_DIR"])
    elif not (base / "agent-devkit").exists() and (base / "claude-devkit").is_dir():
        d = base / "claude-devkit"
    else:
        d = base / "agent-devkit"
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_root() -> Path:
    d = devkit_state_dir() / "ledgers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def metrics_log_path() -> Path:
    return devkit_state_dir() / "task-metrics.jsonl"


def git_info(cwd: Path):
    """Return (worktree_root, common_git_dir) or (cwd, cwd) if outside git."""
    try:
        top = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
        common = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
        if top.returncode == 0 and top.stdout.strip():
            wt = Path(top.stdout.strip()).resolve()
            cg_raw = Path(common.stdout.strip()) if common.returncode == 0 and common.stdout.strip() else wt / ".git"
            cg = (cg_raw if cg_raw.is_absolute() else (wt / cg_raw)).resolve()
            return wt, cg
    except (OSError, subprocess.SubprocessError):
        pass
    resolved = cwd.resolve()
    return resolved, resolved


def ensure_git_exclude(wt: Path) -> None:
    """Idempotently add `.devkit/` to `<git-dir>/info/exclude` without touching `.gitignore`."""
    try:
        r = subprocess.run(
            ["git", "-C", str(wt), "rev-parse", "--git-path", "info/exclude"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return
        raw = Path(r.stdout.strip())
        excl = raw if raw.is_absolute() else (wt / raw)
        excl.parent.mkdir(parents=True, exist_ok=True)
        existing = excl.read_text(encoding="utf-8", errors="replace") if excl.exists() else ""
        lines = {ln.strip() for ln in existing.splitlines()}
        if ".devkit/" in lines or "/.devkit/" in lines or ".devkit" in lines:
            return
        prefix = "" if (not existing or existing.endswith("\n")) else "\n"
        with open(excl, "a", encoding="utf-8") as fh:
            fh.write(f"{prefix}# agent-devkit local task ledger mirror\n.devkit/\n")
    except (OSError, subprocess.SubprocessError):
        pass


def _is_non_claude_host() -> bool:
    plat = (os.environ.get("DEVKIT_PLATFORM") or os.environ.get("CW_HOST_PLATFORM") or "").strip().lower()
    if plat in ("antigravity", "codex", "gemini", "dsh"):
        return True
    if plat in ("claude", "zcode"):
        return False
    return bool(os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or os.environ.get("CODEX_THREAD_ID"))


def _worker_cli() -> str:
    return "worker.py" if _is_non_claude_host() else "worker.sh"


def _reset_session_hint() -> str:
    return "新开会话或压缩上下文" if _is_non_claude_host() else "`/clear`"


def resolve_ledger_target(cwd: Path, task_id: str = ""):
    """Resolve (worktree_root, common_git_dir), honoring DEVKIT_LEDGER_ROOT and parent workspace ledgers."""
    override = (os.environ.get("DEVKIT_LEDGER_ROOT") or "").strip()
    if override and Path(override).is_dir():
        return git_info(Path(override))
    wt, common = git_info(cwd)
    if not task_id:
        return wt, common
    cur_data = load_json(ledger_path(common))
    if any(t.get("id") == task_id for t in cur_data.get("tasks", [])):
        return wt, common
    # Multi-repo workspace (e.g. ops-center root with .worktrees/<slug>/<repo>): roll span up to active workspace ledger
    checked = {wt.resolve()}
    for cand in list(cwd.resolve().parents)[:4]:
        if cand in checked:
            continue
        checked.add(cand)
        if (cand / ".devkit" / "tasks.md").is_file():
            p_wt, p_common = git_info(cand)
            p_data = load_json(ledger_path(p_common))
            if any(t.get("id") == task_id for t in p_data.get("tasks", [])):
                return p_wt, p_common
    return wt, common
def repo_key(common_dir: Path) -> str:
    norm = str(common_dir).replace("\\", "/").lower()
    h = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]
    return f"{common_dir.parent.name}-{h}"


def ledger_path(common_dir: Path) -> Path:
    return state_root() / f"{repo_key(common_dir)}.json"


@contextlib.contextmanager
def file_lock(lock_file: Path):
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_file, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            for _ in range(200):
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            else:
                raise TimeoutError(f"账本仍在使用中：{lock_file}")
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        if os.name == "nt":
            import msvcrt
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        fh.close()


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
    for _ in range(20):
        try:
            os.replace(tmp.name, path)
            return
        except PermissionError:
            time.sleep(0.05)
    os.unlink(tmp.name)
    raise PermissionError(f"无法写入账本 {path}")


def now_ts() -> float:
    override = os.environ.get("DEVKIT_NOW_TS")
    if override:
        try:
            return float(override)
        except ValueError:
            pass
    return time.time()


def now_str(ts: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts if ts is not None else now_ts()))


def fmt_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "-"
    s = int(round(seconds))
    if s < 60:
        return f"{s}s"
    m, sec = divmod(s, 60)
    if m < 60:
        return f"{m}m{sec:02d}s" if sec else f"{m}m"
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m"


def infer_kind(title: str = "", files: str = "", explicit: str = "") -> str:
    """Classify task slice into a standard category for cohort benchmarking."""
    if explicit and explicit.strip().lower() in VALID_KINDS:
        return explicit.strip().lower()
    text = f"{title} {files}".lower()
    if re.search(r"bug|修复|报错|异常|回归|死锁|偶现|crash|fix\b", text):
        return "bugfix"
    if re.search(r"uiux|原型|视觉|配色|样式|暗色|动画|figma|响应式", text):
        return "uiux"
    if re.search(r"\.(?:vue|tsx|jsx|css|scss|less)\b|前端|页面|组件|抽屉|弹窗|表格列", text):
        return "frontend"
    if re.search(r"playwright|e2e|单测|单元测试|集成测试|test_|_test\.|\.spec\.|\.test\.", text):
        return "test"
    if re.search(r"重构|refactor|解耦|瘦身|清理", text):
        return "refactor"
    if re.search(r"架构|adr|契约设计|schema设计|方案", text):
        return "arch"
    if re.search(r"\.(?:md|json|ya?ml|toml|ini|env)\b|配置|文档|readme", text) and not re.search(
        r"\.(?:py|java|go|rs|ts|js|c|cpp)\b", text
    ):
        return "config"
    return "backend"


def task_timing_summary(t: dict, current_ts: float | None = None) -> dict:
    """Compute unified timing metrics (wall_sec, exec_sec, queue_sec, rework_sec, verify_sec)."""
    now = current_ts if current_ts is not None else now_ts()
    started = t.get("started_ts")
    ended = t.get("ended_ts")
    exec_sec = round(float(t.get("exec_sec") or 0.0), 1)
    queue_sec = round(float(t.get("queue_sec") or 0.0), 1)
    rework_sec = round(float(t.get("rework_sec") or 0.0), 1)
    verify_sec = round(float(t.get("verify_sec") or 0.0), 1)

    if started and ended and ended >= started:
        wall_sec = round(ended - started, 1)
    elif started and t.get("status") == "in_progress" and now >= started:
        wall_sec = round(now - started, 1)
    elif exec_sec > 0 or queue_sec > 0:
        wall_sec = round(exec_sec + queue_sec + verify_sec, 1)
    else:
        wall_sec = None

    # If manual start->done was used without worker.sh span hooks, treat wall_sec as exec_sec baseline
    if exec_sec == 0.0 and wall_sec is not None and t.get("status") == "done":
        exec_sec = wall_sec

    return {
        "wall_sec": wall_sec,
        "exec_sec": exec_sec,
        "queue_sec": queue_sec,
        "rework_sec": rework_sec,
        "verify_sec": verify_sec,
    }


def fmt_task_timing_cell(t: dict, current_ts: float | None = None) -> str:
    m = task_timing_summary(t, current_ts)
    if m["wall_sec"] is None:
        return "-"
    prefix = "已跑 " if t.get("status") == "in_progress" else ""
    main = f"{prefix}{fmt_duration(m['wall_sec'])}"
    details = []
    if m["exec_sec"] > 0 and abs((m["wall_sec"] or 0) - m["exec_sec"]) >= 2:
        details.append(f"执行 {fmt_duration(m['exec_sec'])}")
    if m["queue_sec"] >= 1:
        details.append(f"排队 {fmt_duration(m['queue_sec'])}")
    if m["rework_sec"] >= 1:
        details.append(f"返工 {fmt_duration(m['rework_sec'])}")
    if details:
        main += f" <br><sub>({' · '.join(details)})</sub>"
    return main


def ready_tasks(data: dict) -> list:
    tasks = data.get("tasks", [])
    done_ids = {t["id"] for t in tasks if t.get("status") == "done"}
    ready = []
    for t in tasks:
        if t.get("status") in ("done", "in_progress"):
            continue
        deps = [d for d in t.get("deps", []) if d]
        if all(d in done_ids for d in deps):
            ready.append(t)
    return ready


def build_capsule(data: dict, wt: Path) -> str:
    """Produce a strictly <=25-line Fresh-Context Resume Capsule."""
    if not data or (not data.get("goal") and not data.get("tasks")):
        return "（当前仓库暂无活动任务账本）"

    tasks = data.get("tasks", [])
    done = [t for t in tasks if t.get("status") == "done"]
    running = [t for t in tasks if t.get("status") == "in_progress"]
    ready = ready_tasks(data)
    codify_hits = [t for t in tasks if t.get("reworks", 0) >= CODIFY_REWORK_THRESHOLD]

    total_wall = sum((task_timing_summary(t)["wall_sec"] or 0.0) for t in done)
    timing_tag = f" · 累计耗时 {fmt_duration(total_wall)}" if total_wall > 0 else ""

    lines = [
        f"# Fresh-Context 续做胶囊（已完成 {len(done)}/{len(tasks)} 切片{timing_tag}）",
        f"- 目标：{data.get('goal') or '未填写'}",
    ]
    anchors = []
    if data.get("spec"):
        anchors.append(f"Spec `{data['spec']}`")
    if data.get("plan"):
        anchors.append(f"Plan `{data['plan']}`")
    anchors.append("看板 `.devkit/tasks.md`")
    lines.append("- 契约锚点：" + " · ".join(anchors))

    if done:
        recent_done = "，".join(
            f"{t['id']}({t['title'][:14]}·{fmt_duration(task_timing_summary(t)['wall_sec'])})" for t in done[-4:]
        )
        lines.append(f"- 已验收切片：{recent_done}" + (f" 等共 {len(done)} 项" if len(done) > 4 else ""))

    if running:
        lines.append("## 进行中切片")
        for t in running[:2]:
            sid = f" · 会话 `{t['session']}`" if t.get("session") else ""
            dur = fmt_duration(task_timing_summary(t)["wall_sec"])
            lines.append(f"- `{t['id']}` [{t.get('kind', 'backend')}] {t['title']}（已跑 {dur}）{sid}")

    lines.append("## 下一批待派切片")
    if ready:
        for t in ready[:4]:
            ptag = " [P并行]" if t.get("parallel") else ""
            ktag = f"[{t.get('kind', 'backend')}]"
            files = f" | 边界: {t['files']}" if t.get("files") else ""
            vfy = f" | 验证: `{t['verify']}`" if t.get("verify") else ""
            lines.append(f"- `{t['id']}` {ktag}{ptag} {t['title']}{files}{vfy}")
        if len(ready) > 4:
            lines.append(f"- ……另有 {len(ready) - 4} 个就绪切片（详见 `.devkit/tasks.md`）")
    elif len(done) == len(tasks) and tasks:
        lines.append(f"- 全部切片已验收完成，可执行 `{_worker_cli()} ledger stats` 查看同类任务耗时考核。")
    else:
        lines.append("- 暂无无阻塞就绪切片，请检查 `.devkit/tasks.md` 依赖关系。")

    facts = data.get("facts", [])[-3:]
    if facts:
        lines.append("## 关键仓库事实（勿重复摸底）")
        for f in facts:
            lines.append(f"- {f}")

    if codify_hits:
        ids = ", ".join(f"{t['id']}(返工{t['reworks']}次)" for t in codify_hits[:3])
        lines.append(f"## 复利沉淀提醒（Compound Codify）：{ids} 曾多次返工，收尾请评估回写 1 行规则至 CLAUDE.md 或 Taste。")

    if len(lines) > MAX_CAPSULE_LINES:
        lines = lines[: MAX_CAPSULE_LINES - 1] + ["（更多详情见 `.devkit/tasks.md`）"]
    return "\n".join(lines)


def render_markdown(data: dict, wt: Path) -> str:
    """Render readable `.devkit/tasks.md` inside the target project with full timing breakdown."""
    status_icon = {"done": "✅ done", "in_progress": "🔄 running", "pending": "⏳ pending"}
    now = now_ts()
    tasks = data.get("tasks", [])
    parts = [
        f"# Devkit 任务切片看板：{data.get('goal') or wt.name}",
        "",
        f"> 更新于 `{data.get('updated_at', now_str(now))}` · 本目录已自动加入 `.git/info/exclude`（不污染 `git status` 与提交历史）",
        "",
    ]
    if data.get("spec") or data.get("plan"):
        parts.append("## 关联契约")
        if data.get("spec"):
            parts.append(f"- **Spec**: `{data['spec']}`")
        if data.get("plan"):
            parts.append(f"- **Plan / ADR**: `{data['plan']}`")
        parts.append("")

    # Feature-level timing overview
    done_tasks = [t for t in tasks if t.get("status") == "done"]
    if done_tasks:
        sum_wall = sum((task_timing_summary(t, now)["wall_sec"] or 0.0) for t in done_tasks)
        sum_exec = sum(task_timing_summary(t, now)["exec_sec"] for t in done_tasks)
        sum_queue = sum(task_timing_summary(t, now)["queue_sec"] for t in done_tasks)
        sum_rw = sum(task_timing_summary(t, now)["rework_sec"] for t in done_tasks)
        fpy = round(100 * sum(1 for t in done_tasks if t.get("reworks", 0) == 0) / len(done_tasks))
        rw_pct = round(100 * sum_rw / max(1.0, sum_exec)) if sum_exec > 0 else 0
        parts.append(
            f"**耗时概览（已完成 {len(done_tasks)}/{len(tasks)} 项）**：累计总耗时 `{fmt_duration(sum_wall)}` · "
            f"纯执行 `{fmt_duration(sum_exec)}` · 排队等待 `{fmt_duration(sum_queue)}` · "
            f"返工损耗 `{fmt_duration(sum_rw)}`（{rw_pct}%） · 一次通过率 `{fpy}%`"
        )
        parts.append("")

    parts.append("## 原子切片列表")
    parts.append("")
    parts.append("| ID | 类型 | 状态 | 并行 | 依赖 | 返工 | 耗时（总计 / 拆解） | 执行者/会话 | 目标与文件边界 | 验证命令 |")
    parts.append("| :--- | :---: | :--- | :---: | :--- | :---: | :--- | :--- | :--- | :--- |")
    for t in tasks:
        st = status_icon.get(t.get("status", "pending"), t.get("status", "pending"))
        kind = f"`{t.get('kind') or infer_kind(t.get('title', ''), t.get('files', ''))}`"
        par = "`[P]`" if t.get("parallel") else "-"
        deps = ", ".join(t.get("deps") or []) or "-"
        rw = str(t.get("reworks", 0))
        dur_cell = fmt_task_timing_cell(t, now)
        who_parts = [x for x in (t.get("executor"), t.get("model"), t.get("session")) if x]
        sid = f"`{' / '.join(who_parts[:2])}`" if who_parts else "-"
        goal_cell = t.get("title", "")
        if t.get("files"):
            goal_cell += f" <br><sub>`{t['files']}`</sub>"
        if t.get("note"):
            goal_cell += f" <br><sub>结论：{t['note']}</sub>"
        vfy = f"`{t['verify']}`" if t.get("verify") else "-"
        parts.append(
            f"| `{t['id']}` | {kind} | {st} | {par} | {deps} | {rw} | {dur_cell} | {sid} | {goal_cell} | {vfy} |"
        )
    parts.append("")

    if data.get("facts"):
        parts.append("## 已核实的仓库事实与踩坑记录")
        parts.append("")
        for f in data["facts"]:
            parts.append(f"- {f}")
        parts.append("")

    parts.append("## `/clear` 跨会话续做胶囊（可直接复制给新会话）")
    parts.append("")
    parts.append("```markdown")
    parts.append(build_capsule(data, wt))
    parts.append("```")
    parts.append("")
    return "\n".join(parts)


def sync_markdown_mirror(data: dict, wt: Path) -> Path:
    ensure_git_exclude(wt)
    md_dir = wt / ".devkit"
    md_dir.mkdir(parents=True, exist_ok=True)
    md_path = md_dir / "tasks.md"
    md_path.write_text(render_markdown(data, wt), encoding="utf-8")
    return md_path


def find_or_create_task(data: dict, tid: str) -> dict:
    tasks = data.setdefault("tasks", [])
    for t in tasks:
        if t["id"] == tid:
            return t
    item = {
        "id": tid,
        "title": tid,
        "kind": "backend",
        "status": "pending",
        "reworks": 0,
        "deps": [],
        "parallel": False,
        "created_ts": now_ts(),
        "exec_sec": 0.0,
        "queue_sec": 0.0,
        "rework_sec": 0.0,
        "verify_sec": 0.0,
    }
    tasks.append(item)
    return item


def record_span(
    cwd: Path,
    task_id: str,
    phase: str,
    started_ts: float,
    ended_ts: float,
    queue_sec: float = 0.0,
    exit_code: int = 0,
    is_resume: bool = False,
    executor: str = "",
    model: str = "",
) -> None:
    """Called automatically by capacity.py whenever DEVKIT_TASK=<id> finishes an execution span."""
    if not task_id:
        return
    wt, common = resolve_ledger_target(cwd, task_id=task_id)
    jpath = ledger_path(common)
    lock = jpath.with_suffix(".lock")
    elapsed = max(0.0, round(ended_ts - started_ts, 1))
    q_sec = max(0.0, round(queue_sec, 1))

    with file_lock(lock):
        data = load_json(jpath)
        if not data:
            data = {"repo": str(wt), "goal": wt.name, "spec": "", "plan": "", "tasks": [], "facts": []}
        t = find_or_create_task(data, task_id)
        if not t.get("started_ts") or started_ts - q_sec < t["started_ts"]:
            t["started_ts"] = round(started_ts - q_sec, 2)
            t["started_at"] = now_str(t["started_ts"])
        if t.get("status") == "pending":
            t["status"] = "in_progress"

        t["queue_sec"] = round(float(t.get("queue_sec") or 0.0) + q_sec, 1)
        if phase == "verify":
            t["verify_sec"] = round(float(t.get("verify_sec") or 0.0) + elapsed, 1)
        else:
            t["exec_sec"] = round(float(t.get("exec_sec") or 0.0) + elapsed, 1)
            if is_resume or int(t.get("reworks", 0)) > 0:
                t["rework_sec"] = round(float(t.get("rework_sec") or 0.0) + elapsed, 1)

        if executor and executor != "auto":
            t["executor"] = executor
        if model:
            t["model"] = model

        spans = t.setdefault("spans", [])
        spans.append(
            {
                "phase": phase,
                "started_at": now_str(started_ts),
                "elapsed_sec": elapsed,
                "queue_sec": q_sec,
                "exit_code": exit_code,
                "resume": bool(is_resume),
                "executor": executor or "",
                "model": model or "",
            }
        )
        data["updated_at"] = now_str(ended_ts)
        save_json(jpath, data)
        sync_markdown_mirror(data, wt)


def append_completed_metric(common_dir: Path, wt: Path, data: dict, t: dict) -> None:
    """Persist completed task metrics to append-only JSONL for cross-feature benchmarking."""
    m = task_timing_summary(t)
    record = {
        "repo_key": repo_key(common_dir),
        "repo": wt.name,
        "goal": data.get("goal", ""),
        "task_id": t["id"],
        "title": t.get("title", ""),
        "kind": t.get("kind") or infer_kind(t.get("title", ""), t.get("files", "")),
        "parallel": bool(t.get("parallel")),
        "reworks": int(t.get("reworks", 0)),
        "verdict": t.get("verdict", "通过"),
        "executor": t.get("executor") or "auto",
        "model": t.get("model") or "default",
        "started_ts": t.get("started_ts"),
        "ended_ts": t.get("ended_ts"),
        "completed_at": now_str(t.get("ended_ts")),
        **m,
    }
    log_file = metrics_log_path()
    with file_lock(log_file.with_suffix(".lock")):
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def load_benchmark_records(common_dir: Path, current_data: dict, all_repos: bool = False, kind_filter: str = "") -> list:
    rk = repo_key(common_dir)
    records = []
    seen_keys = set()
    log_file = metrics_log_path()
    if log_file.exists():
        for ln in log_file.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if not all_repos and rec.get("repo_key") != rk:
                continue
            if kind_filter and rec.get("kind") != kind_filter:
                continue
            dedup = (rec.get("repo_key"), rec.get("goal"), rec.get("task_id"), rec.get("ended_ts"))
            seen_keys.add(dedup)
            records.append(rec)

    # Also include completed tasks from active ledger if not yet in seen_keys
    for t in current_data.get("tasks", []):
        if t.get("status") != "done":
            continue
        k = t.get("kind") or infer_kind(t.get("title", ""), t.get("files", ""))
        if kind_filter and k != kind_filter:
            continue
        dedup = (rk, current_data.get("goal", ""), t["id"], t.get("ended_ts"))
        if dedup not in seen_keys:
            m = task_timing_summary(t)
            records.append(
                {
                    "repo_key": rk,
                    "repo": common_dir.parent.name,
                    "goal": current_data.get("goal", ""),
                    "task_id": t["id"],
                    "title": t.get("title", ""),
                    "kind": k,
                    "reworks": int(t.get("reworks", 0)),
                    "executor": t.get("executor") or "auto",
                    "model": t.get("model") or "default",
                    **m,
                }
            )
    return records


def render_stats_report(records: list, all_repos: bool = False, as_json: bool = False) -> str:
    if not records:
        return json.dumps({"count": 0, "by_kind": {}}, ensure_ascii=False) if as_json else "暂无已完成任务的耗时考核记录。"

    by_kind: dict[str, list] = {}
    by_exec: dict[str, list] = {}
    for r in records:
        by_kind.setdefault(r.get("kind") or "backend", []).append(r)
        ek = f"{r.get('executor') or 'auto'}/{r.get('model') or 'default'}"
        by_exec.setdefault(ek, []).append(r)

    summary_kinds = {}
    recommendations = []

    for k, items in sorted(by_kind.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        walls = sorted(float(x["wall_sec"]) for x in items if x.get("wall_sec") is not None)
        execs = sorted(float(x.get("exec_sec") or 0.0) for x in items)
        avg_q = sum(float(x.get("queue_sec") or 0.0) for x in items) / len(items)
        sum_exec = sum(execs)
        sum_rw = sum(float(x.get("rework_sec") or 0.0) for x in items)
        fpy = round(100 * sum(1 for x in items if int(x.get("reworks", 0)) == 0) / len(items))
        rw_share = round(100 * sum_rw / max(1.0, sum_exec)) if sum_exec > 0 else 0
        p50_wall = round(percentile(walls, 50), 1) if walls else 0.0
        p90_wall = round(percentile(walls, 90), 1) if walls else 0.0
        p50_exec = round(percentile(execs, 50), 1) if execs else 0.0

        summary_kinds[k] = {
            "count": len(items),
            "p50_wall_sec": p50_wall,
            "p90_wall_sec": p90_wall,
            "p50_exec_sec": p50_exec,
            "avg_queue_sec": round(avg_q, 1),
            "first_pass_yield_pct": fpy,
            "rework_time_share_pct": rw_share,
        }

        if fpy < 70 or rw_share >= 30:
            recommendations.append(
                f"- **`{k}` 类返工损耗偏高**（一次通过率 {fpy}%，返工占执行时长 {rw_share}%）：建议派工前先跑 `evidence` 锁死入口行号，并将高频返工原因沉淀至 `CLAUDE.md`。"
            )
        if avg_q >= 30 and p50_wall > 0 and (avg_q / max(1.0, p50_wall)) >= 0.2:
            recommendations.append(
                f"- **`{k}` 类本机排队等待偏高**（平均等名额 {fmt_duration(avg_q)}）：建议多用远程通道并行，或跑 `worker.sh clean --apply` 释放宿主机内存。"
            )
        if fpy >= 90 and len(items) >= 2 and p50_exec >= 180:
            recommendations.append(
                f"- **`{k}` 类一次通过率稳定（{fpy}%）但单次执行偏慢（P50 {fmt_duration(p50_exec)}）**：常规小修可切 `DEVKIT_MODEL=quick` 或进一步拆细 `[P]` 并行切片提速。"
            )

    if as_json:
        return json.dumps(
            {"scope": "all_repos" if all_repos else "current_repo", "count": len(records), "by_kind": summary_kinds, "recommendations": recommendations},
            ensure_ascii=False,
            indent=2,
        )

    scope_label = "跨仓库全量" if all_repos else "当前仓库"
    lines = [
        f"# 同类任务完成时间考核与优化报告（{scope_label} · 共 {len(records)} 项已完成切片）",
        "",
        "## 1. 按任务类型（Kind）耗时基准",
        "| 任务类型 | 样本数 | P50 总耗时 | P90 长尾耗时 | P50 纯执行 | 平均排队 | 一次通过率 (FPY) | 返工耗时占比 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for k, s in summary_kinds.items():
        lines.append(
            f"| `{k}` | {s['count']} | {fmt_duration(s['p50_wall_sec'])} | {fmt_duration(s['p90_wall_sec'])} | "
            f"{fmt_duration(s['p50_exec_sec'])} | {fmt_duration(s['avg_queue_sec'])} | "
            f"{s['first_pass_yield_pct']}% | {s['rework_time_share_pct']}% |"
        )

    lines.extend(["", "## 2. 按执行者 / 档位效率对比", "| 执行者 / 档位 | 样本数 | P50 纯执行 | 一次通过率 (FPY) |", "| :--- | :---: | :---: | :---: |"])
    for ek, items in sorted(by_exec.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        execs = sorted(float(x.get("exec_sec") or 0.0) for x in items)
        fpy = round(100 * sum(1 for x in items if int(x.get("reworks", 0)) == 0) / len(items))
        lines.append(f"| `{ek}` | {len(items)} | {fmt_duration(percentile(execs, 50))} | {fpy}% |")

    if recommendations:
        lines.extend(["", "## 3. 瓶颈诊断与提速建议", *recommendations])
    return "\n".join(lines)


def pending_path(common: Path) -> Path:
    """Independent of task resets. Linked worktrees share their primary checkout's workspace."""
    project = common.parent if common.name == ".git" else common
    override = os.environ.get("DEVKIT_LEDGER_ROOT", "").strip()
    if override and not Path(override).is_dir():
        raise SystemExit("DEVKIT_LEDGER_ROOT 目录不存在，无法确定待定事项归属")
    if not override:
        for parent in (project, *project.parents):
            if (parent / ".ai" / "specs").is_dir():
                project = parent
                break
    return devkit_state_dir() / "pending" / f"{repo_key(project)}.json"


def required_text(value: str) -> str:
    value = value.strip()
    if not value or not value.isprintable():
        raise argparse.ArgumentTypeError("请提供非空的单行文字")
    return value


def pending_key(value: str) -> str:
    if not re.fullmatch(r"[\w.-]{1,64}", value):
        raise argparse.ArgumentTypeError("主题和编号用文字、数字、点、下划线或短横线，最多 64 字")
    return value.casefold()


def pending_parser(sub) -> None:
    cmd = sub.add_parser("pending", help="按项目跟踪跨会话待定事项，默认列出未决项")
    actions = cmd.add_subparsers(dest="action")
    actions.add_parser("list").add_argument("--all", action="store_true", help="包括已裁定事项")
    for name in ("add", "resolve", "check"):
        p = actions.add_parser(name)
        p.add_argument("scope", type=pending_key, help="稳定的业务主题，跨需求沿用")
        if name == "check":
            continue
        p.add_argument("key", type=pending_key)
        p.add_argument("question" if name == "add" else "decision", type=required_text)
        if name == "add":
            p.add_argument("--impact", type=required_text, required=True)
        p.add_argument("--source", type=required_text, required=True, help="问题来源或裁定依据")


def read_pending(path: Path) -> dict:
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, dict) or not all(
            isinstance(row, dict) and {"question", "impact", "source"} <= row.keys()
            and ("decision" in row) == ("evidence" in row)
            for row in records.values()
        ):
            raise ValueError("格式无效")
        return records
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise SystemExit(f"无法核对待定事项，请检查 {path}：{exc}") from exc


def run_pending(args, path: Path, parser) -> None:
    if args.action in ("add", "resolve"):
        key = f"{args.scope}/{args.key}"
        with file_lock(path.with_suffix(".lock")):
            records = read_pending(path)
            if args.action == "add":
                if key in records:
                    parser.error(f"{key} 已存在，请核对原记录，勿覆盖")
                records[key] = dict(question=args.question, impact=args.impact, source=args.source, created=now_str())
            else:
                if key not in records or "decision" in records[key]:
                    parser.error(f"未找到待定的 {key}，请用 pending list --all 核对")
                records[key].update(decision=args.decision, evidence=args.source, resolved=now_str())
            save_json(path, records)
        print(f"{key} 已登记" if args.action == "add" else f"{key} 已记录裁定")
        return

    count = 0
    for key, row in read_pending(path).items():
        if args.action == "check" and key.partition("/")[0] != args.scope:
            continue
        resolved = "decision" in row
        if resolved and not getattr(args, "all", False):
            continue
        print(f"[{'已裁定' if resolved else '待定'}] {key}  {row['question']}（{row['source']}）")
        print(f"  影响：{row['impact']}")
        if resolved:
            print(f"  结论：{row['decision']}（{row['evidence']}）")
        count += 1
    if not count:
        print("没有匹配的待定事项" if args.action != "check" else f"{args.scope} 没有未决项")
    elif args.action == "check":
        raise SystemExit(1)


def pending_summary(path: Path) -> str:
    keys = [k for k, v in read_pending(path).items() if "decision" not in v]
    if not keys:
        return ""
    return f"待定 {len(keys)} 项（{', '.join(keys[:3])}），用 {_worker_cli()} ledger pending 查看并核对相关范围。"



def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(prog="worker.sh ledger")
    sub = parser.add_subparsers(dest="cmd", required=True)

    pending_parser(sub)
    p_init = sub.add_parser("init")
    p_init.add_argument("goal")
    p_init.add_argument("--spec", default="")
    p_init.add_argument("--plan", default="")
    p_init.add_argument("--reset", action="store_true")
    p_init.add_argument("--keep-tasks", action="store_true")

    p_add = sub.add_parser("add")
    p_add.add_argument("id")
    p_add.add_argument("title")
    p_add.add_argument("--kind", default="")
    p_add.add_argument("--files", default="")
    p_add.add_argument("--verify", default="")
    p_add.add_argument("--deps", default="")
    p_add.add_argument("--parallel", action="store_true")

    p_start = sub.add_parser("start")
    p_start.add_argument("id")
    p_start.add_argument("--kind", default="")
    p_start.add_argument("--worktree", default="")
    p_start.add_argument("--session", default="")

    p_rw = sub.add_parser("rework")
    p_rw.add_argument("id")
    p_rw.add_argument("reason")
    p_rw.add_argument("--session", default="")

    p_done = sub.add_parser("done")
    p_done.add_argument("id")
    p_done.add_argument("--session", default="")
    p_done.add_argument("--verdict", default="通过")
    p_done.add_argument("--executor", default="")
    p_done.add_argument("--model", default="")
    p_done.add_argument("--note", default="")

    p_fact = sub.add_parser("fact")
    p_fact.add_argument("text")

    p_stats = sub.add_parser("stats")
    p_stats.add_argument("--kind", default="")
    p_stats.add_argument("--all-repos", action="store_true")
    p_stats.add_argument("--json", action="store_true")

    sub.add_parser("capsule")
    p_st = sub.add_parser("status")
    p_st.add_argument("--quiet-empty", action="store_true")
    sub.add_parser("clear")

    args = parser.parse_args()
    wt, common = resolve_ledger_target(Path.cwd())
    if args.cmd == "pending":
        run_pending(args, pending_path(common), parser)
        return
    if args.cmd in ("status", "capsule"):
        reminder = pending_summary(pending_path(common))
        if reminder:
            print(reminder)
    jpath = ledger_path(common)
    lock = jpath.with_suffix(".lock")
    ts = now_ts()

    with file_lock(lock):
        data = load_json(jpath)

        if args.cmd == "clear":
            if jpath.exists():
                jpath.unlink()
            mirror = wt / ".devkit" / "tasks.md"
            if mirror.exists():
                mirror.unlink()
            print("已清空当前仓库的活动任务切片账本与 .devkit/tasks.md（待定事项与历史耗时记录保留）。")
            return

        if args.cmd == "stats":
            recs = load_benchmark_records(common, data, all_repos=args.all_repos, kind_filter=args.kind.strip().lower())
            print(render_stats_report(recs, all_repos=args.all_repos, as_json=args.json))
            return

        if args.cmd == "status":
            if not data or (not data.get("goal") and not data.get("tasks")):
                if not args.quiet_empty:
                    print("任务切片账本: 空（无进行中多切片计划）")
                return
            tasks = data.get("tasks", [])
            done_tasks = [t for t in tasks if t.get("status") == "done"]
            run_n = sum(1 for t in tasks if t.get("status") == "in_progress")
            rdy = [t["id"] + ("[P]" if t.get("parallel") else "") for t in ready_tasks(data)]
            codify = [t["id"] for t in tasks if t.get("reworks", 0) >= CODIFY_REWORK_THRESHOLD]
            sum_wall = sum((task_timing_summary(t, ts)["wall_sec"] or 0.0) for t in done_tasks)
            dur_str = f" · 已完成累计 {fmt_duration(sum_wall)}" if sum_wall > 0 else ""
            print(
                f"任务切片账本: 「{data.get('goal', '')}」 已完成 {len(done_tasks)}/{len(tasks)}{dur_str} · 进行中 {run_n}"
                + (f" · 就绪待派 {', '.join(rdy[:5])}" if rdy else "")
                + (f" · 复利候选 {', '.join(codify)}" if codify else "")
                + f" · 镜像 {(wt / '.devkit' / 'tasks.md').as_posix()}"
            )
            return

        if args.cmd == "capsule":
            capsule = build_capsule(data, wt)
            if reminder:
                capsule = "\n".join(capsule.splitlines()[:MAX_CAPSULE_LINES - 1])
            print(capsule)
            return

        if args.cmd == "init":
            goal_changed = bool(data and data.get("goal") and data.get("goal") != args.goal)
            if args.reset or not data or (goal_changed and not args.keep_tasks):
                data = {
                    "repo": str(wt),
                    "goal": args.goal,
                    "spec": args.spec,
                    "plan": args.plan,
                    "created_ts": ts,
                    "tasks": [],
                    "facts": [],
                }
            else:
                data["goal"] = args.goal
                if args.spec:
                    data["spec"] = args.spec
                if args.plan:
                    data["plan"] = args.plan
            data["updated_at"] = now_str(ts)
            save_json(jpath, data)
            md = sync_markdown_mirror(data, wt)
            reset_note = "（检测到新目标，已自动重置旧任务切片）" if (goal_changed and not args.keep_tasks and not args.reset) else ""
            print(f"已初始化任务账本：{args.goal}{reset_note}（镜像：{md}）")
            return

        if not data:
            data = {"repo": str(wt), "goal": wt.name, "spec": "", "plan": "", "created_ts": ts, "tasks": [], "facts": []}

        if args.cmd == "add":
            t = find_or_create_task(data, args.id)
            t["title"] = args.title
            if args.files:
                t["files"] = args.files
            if args.verify:
                t["verify"] = args.verify
            if args.deps:
                t["deps"] = [x.strip() for x in args.deps.split(",") if x.strip()]
            if args.parallel:
                t["parallel"] = True
            if args.kind or not t.get("kind_explicit"):
                t["kind"] = infer_kind(t.get("title", ""), t.get("files", ""), args.kind)
                if args.kind:
                    t["kind_explicit"] = True
            data["updated_at"] = now_str(ts)
            save_json(jpath, data)
            md = sync_markdown_mirror(data, wt)
            print(f"已登记切片 {args.id} [{t['kind']}]：{args.title}（镜像：{md}）")

        elif args.cmd == "start":
            t = find_or_create_task(data, args.id)
            t["status"] = "in_progress"
            if not t.get("started_ts"):
                t["started_ts"] = ts
                t["started_at"] = now_str(ts)
            if args.kind:
                t["kind"] = infer_kind(t.get("title", ""), t.get("files", ""), args.kind)
            elif not t.get("kind"):
                t["kind"] = infer_kind(t.get("title", ""), t.get("files", ""))
            if args.worktree:
                t["worktree"] = args.worktree
            if args.session:
                t["session"] = args.session
            data["updated_at"] = now_str(ts)
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            print(f"切片 {args.id} [{t['kind']}] 已开始计时（{t['started_at']}）。")

        elif args.cmd == "rework":
            t = find_or_create_task(data, args.id)
            t["reworks"] = int(t.get("reworks", 0)) + 1
            t["status"] = "in_progress"
            if not t.get("started_ts"):
                t["started_ts"] = ts
                t["started_at"] = now_str(ts)
            if args.session:
                t["session"] = args.session
            history = t.setdefault("rework_notes", [])
            history.append(f"{now_str(ts)}: {args.reason}")
            data["updated_at"] = now_str(ts)
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            msg = f"切片 {args.id} 记第 {t['reworks']} 次返工：{args.reason}"
            if t["reworks"] >= CODIFY_REWORK_THRESHOLD:
                msg += "\n[Compound Codify 候选] 同一切片返工 ≥2 次：验收后请评估是否将踩坑根因提炼为 1 行规则沉淀至最近 CLAUDE.md 或本地 Taste。"
            print(msg)

        elif args.cmd == "done":
            t = find_or_create_task(data, args.id)
            if not t.get("started_ts"):
                t["started_ts"] = t.get("created_ts") or ts
                t["started_at"] = now_str(t["started_ts"])
            t["ended_ts"] = ts
            t["ended_at"] = now_str(ts)
            t["status"] = "done"
            t["verdict"] = args.verdict
            t["kind"] = infer_kind(t.get("title", ""), t.get("files", ""), t.get("kind", ""))
            if args.session:
                t["session"] = args.session
            if args.executor:
                t["executor"] = args.executor
            if args.model:
                t["model"] = args.model
            if args.note:
                t["note"] = args.note
            data["updated_at"] = now_str(ts)
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            append_completed_metric(common, wt, data, t)

            m = task_timing_summary(t, ts)
            done_n = sum(1 for x in data["tasks"] if x.get("status") == "done")
            total_n = len(data["tasks"])
            extra = ""
            if done_n < total_n and done_n >= 2:
                extra = f" 建议运行 `{_worker_cli()} ledger capsule` 后提示用户{_reset_session_hint()}开启零腐烂新会话续做下一片。"
            print(
                f"切片 {args.id} [{t['kind']}] 已结账（总耗时 {fmt_duration(m['wall_sec'])} · "
                f"执行 {fmt_duration(m['exec_sec'])} · 排队 {fmt_duration(m['queue_sec'])} · "
                f"返工 {fmt_duration(m['rework_sec'])} | 进度 {done_n}/{total_n}）。{extra}"
            )

        elif args.cmd == "fact":
            facts = data.setdefault("facts", [])
            if args.text not in facts:
                facts.append(args.text)
            data["updated_at"] = now_str(ts)
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            print(f"已记录关键仓库事实：{args.text}")


if __name__ == "__main__":
    main()
