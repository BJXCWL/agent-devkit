"""Anti-Context-Rot Task Ledger for claude-devkit (Fresh-Context / Ralph Loop).

Maintains a cross-worktree, cross-`/clear` state machine with dual persistence:
  1. Canonical locked JSON state in `${XDG_STATE_HOME:-~/.local/state}/claude-devkit/ledgers/<repo-hash>.json`
  2. Human-readable live mirror at `<worktree>/.devkit/tasks.md`, automatically added to
     `git rev-parse --git-path info/exclude` so `git status`, `.gitignore`, and read-only
     workspace fingerprints remain 100% clean.

CLI (invoked via `bash worker.sh ledger ...`):
  ledger init "<goal>" [--spec <path>] [--plan <path>] [--reset]
  ledger add <id> "<title>" [--files "<paths>"] [--verify "<cmd>"] [--deps "T-01"] [--parallel]
  ledger start <id> [--worktree "<path>"] [--session "<sid>"]
  ledger rework <id> "<reason>" [--session "<sid>"]
  ledger done <id> [--session "<sid>"] [--verdict "通过"] [--note "<summary/fact>"]
  ledger fact "<repo invariant or pitfall>"
  ledger capsule
  ledger status
  ledger clear
"""
import argparse
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MAX_CAPSULE_LINES = 25
CODIFY_REWORK_THRESHOLD = 2


def state_root() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "state"
    d = base / "claude-devkit" / "ledgers"
    d.mkdir(parents=True, exist_ok=True)
    return d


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
            fh.write(f"{prefix}# claude-devkit local task ledger mirror\n.devkit/\n")
    except (OSError, subprocess.SubprocessError):
        pass


def ledger_path(common_dir: Path) -> Path:
    norm = str(common_dir).replace("\\", "/").lower()
    h = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]
    return state_root() / f"{common_dir.parent.name}-{h}.json"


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


def now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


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

    lines = [
        f"# Fresh-Context 续做胶囊（已完成 {len(done)}/{len(tasks)} 切片）",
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
        recent_done = "，".join(f"{t['id']}({t['title'][:18]})" for t in done[-4:])
        lines.append(f"- 已验收切片：{recent_done}" + (f" 等共 {len(done)} 项" if len(done) > 4 else ""))

    if running:
        lines.append("## 进行中切片")
        for t in running[:2]:
            sid = f" · 会话 `{t['session']}`" if t.get("session") else ""
            lines.append(f"- `{t['id']}` {t['title']}{sid}")

    lines.append("## 下一批待派切片")
    if ready:
        for t in ready[:4]:
            ptag = " [P并行]" if t.get("parallel") else ""
            files = f" | 边界: {t['files']}" if t.get("files") else ""
            vfy = f" | 验证: `{t['verify']}`" if t.get("verify") else ""
            lines.append(f"- `{t['id']}`{ptag} {t['title']}{files}{vfy}")
        if len(ready) > 4:
            lines.append(f"- ……另有 {len(ready) - 4} 个就绪切片（详见 `.devkit/tasks.md`）")
    elif len(done) == len(tasks) and tasks:
        lines.append("- 全部切片已验收完成，可执行集成验证与收尾沉淀。")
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

    # Hard cap to MAX_CAPSULE_LINES
    if len(lines) > MAX_CAPSULE_LINES:
        lines = lines[: MAX_CAPSULE_LINES - 1] + ["（更多详情见 `.devkit/tasks.md`）"]
    return "\n".join(lines)


def render_markdown(data: dict, wt: Path) -> str:
    """Render readable `.devkit/tasks.md` inside the target project."""
    status_icon = {"done": "✅ done", "in_progress": "🔄 running", "pending": "⏳ pending"}
    parts = [
        f"# Devkit 任务切片看板：{data.get('goal') or wt.name}",
        "",
        f"> 更新于 `{data.get('updated_at', now_str())}` · 本目录已自动加入 `.git/info/exclude`（不污染 `git status` 与提交历史）",
        "",
    ]
    if data.get("spec") or data.get("plan"):
        parts.append("## 关联契约")
        if data.get("spec"):
            parts.append(f"- **Spec**: `{data['spec']}`")
        if data.get("plan"):
            parts.append(f"- **Plan / ADR**: `{data['plan']}`")
        parts.append("")

    parts.append("## 原子切片列表")
    parts.append("")
    parts.append("| ID | 状态 | 并行 | 依赖 | 返工 | 会话 ID | 目标与文件边界 | 验证命令 |")
    parts.append("| :--- | :--- | :---: | :--- | :---: | :--- | :--- | :--- |")
    for t in data.get("tasks", []):
        st = status_icon.get(t.get("status", "pending"), t.get("status", "pending"))
        par = "`[P]`" if t.get("parallel") else "-"
        deps = ", ".join(t.get("deps") or []) or "-"
        rw = str(t.get("reworks", 0))
        sid = f"`{t['session']}`" if t.get("session") else "-"
        goal_cell = t.get("title", "")
        if t.get("files"):
            goal_cell += f" <br><sub>`{t['files']}`</sub>"
        if t.get("note"):
            goal_cell += f" <br><sub>结论：{t['note']}</sub>"
        vfy = f"`{t['verify']}`" if t.get("verify") else "-"
        parts.append(f"| `{t['id']}` | {st} | {par} | {deps} | {rw} | {sid} | {goal_cell} | {vfy} |")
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
    item = {"id": tid, "title": tid, "status": "pending", "reworks": 0, "deps": [], "parallel": False}
    tasks.append(item)
    return item


def main() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = argparse.ArgumentParser(prog="worker.sh ledger")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("goal")
    p_init.add_argument("--spec", default="")
    p_init.add_argument("--plan", default="")
    p_init.add_argument("--reset", action="store_true")

    p_add = sub.add_parser("add")
    p_add.add_argument("id")
    p_add.add_argument("title")
    p_add.add_argument("--files", default="")
    p_add.add_argument("--verify", default="")
    p_add.add_argument("--deps", default="")
    p_add.add_argument("--parallel", action="store_true")

    p_start = sub.add_parser("start")
    p_start.add_argument("id")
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
    p_done.add_argument("--note", default="")

    p_fact = sub.add_parser("fact")
    p_fact.add_argument("text")

    sub.add_parser("capsule")
    p_st = sub.add_parser("status")
    p_st.add_argument("--quiet-empty", action="store_true")
    sub.add_parser("clear")

    args = parser.parse_args()
    wt, common = git_info(Path.cwd())
    jpath = ledger_path(common)
    lock = jpath.with_suffix(".lock")

    with file_lock(lock):
        data = load_json(jpath)

        if args.cmd == "clear":
            if jpath.exists():
                jpath.unlink()
            mirror = wt / ".devkit" / "tasks.md"
            if mirror.exists():
                mirror.unlink()
            print("已清空当前仓库的任务切片账本与 .devkit/tasks.md。")
            return

        if args.cmd == "status":
            if not data or (not data.get("goal") and not data.get("tasks")):
                if not args.quiet_empty:
                    print("任务切片账本: 空（无进行中多切片计划）")
                return
            tasks = data.get("tasks", [])
            done_n = sum(1 for t in tasks if t.get("status") == "done")
            run_n = sum(1 for t in tasks if t.get("status") == "in_progress")
            rdy = [t["id"] + ("[P]" if t.get("parallel") else "") for t in ready_tasks(data)]
            codify = [t["id"] for t in tasks if t.get("reworks", 0) >= CODIFY_REWORK_THRESHOLD]
            print(
                f"任务切片账本: 「{data.get('goal', '')}」 已完成 {done_n}/{len(tasks)} · 进行中 {run_n}"
                + (f" · 就绪待派 {', '.join(rdy[:5])}" if rdy else "")
                + (f" · 复利候选 {', '.join(codify)}" if codify else "")
                + f" · 镜像 {(wt / '.devkit' / 'tasks.md').as_posix()}"
            )
            return

        if args.cmd == "capsule":
            print(build_capsule(data, wt))
            return

        if args.cmd == "init":
            if args.reset or not data:
                data = {"repo": str(wt), "goal": args.goal, "spec": args.spec, "plan": args.plan, "tasks": [], "facts": []}
            else:
                data["goal"] = args.goal
                if args.spec:
                    data["spec"] = args.spec
                if args.plan:
                    data["plan"] = args.plan
            data["updated_at"] = now_str()
            save_json(jpath, data)
            md = sync_markdown_mirror(data, wt)
            print(f"已初始化任务账本：{args.goal}（镜像：{md}）")
            return

        if not data:
            data = {"repo": str(wt), "goal": wt.name, "spec": "", "plan": "", "tasks": [], "facts": []}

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
            data["updated_at"] = now_str()
            save_json(jpath, data)
            md = sync_markdown_mirror(data, wt)
            print(f"已登记切片 {args.id}：{args.title}（镜像：{md}）")

        elif args.cmd == "start":
            t = find_or_create_task(data, args.id)
            t["status"] = "in_progress"
            if args.worktree:
                t["worktree"] = args.worktree
            if args.session:
                t["session"] = args.session
            data["updated_at"] = now_str()
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            print(f"切片 {args.id} 已标记为进行中。")

        elif args.cmd == "rework":
            t = find_or_create_task(data, args.id)
            t["reworks"] = int(t.get("reworks", 0)) + 1
            t["status"] = "in_progress"
            if args.session:
                t["session"] = args.session
            history = t.setdefault("rework_notes", [])
            history.append(f"{now_str()}: {args.reason}")
            data["updated_at"] = now_str()
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            msg = f"切片 {args.id} 记第 {t['reworks']} 次返工：{args.reason}"
            if t["reworks"] >= CODIFY_REWORK_THRESHOLD:
                msg += "\n[Compound Codify 候选] 同一切片返工 ≥2 次：验收后请评估是否将踩坑根因提炼为 1 行规则沉淀至最近 CLAUDE.md 或本地 Taste。"
            print(msg)

        elif args.cmd == "done":
            t = find_or_create_task(data, args.id)
            t["status"] = "done"
            t["verdict"] = args.verdict
            if args.session:
                t["session"] = args.session
            if args.note:
                t["note"] = args.note
            data["updated_at"] = now_str()
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            done_n = sum(1 for x in data["tasks"] if x.get("status") == "done")
            total_n = len(data["tasks"])
            extra = ""
            if done_n < total_n and done_n >= 2:
                extra = " 建议运行 `worker.sh ledger capsule` 后提示用户 `/clear` 开启零腐烂新会话续做下一片。"
            print(f"切片 {args.id} 已结账（{done_n}/{total_n} 完成）。{extra}")

        elif args.cmd == "fact":
            facts = data.setdefault("facts", [])
            if args.text not in facts:
                facts.append(args.text)
            data["updated_at"] = now_str()
            save_json(jpath, data)
            sync_markdown_mirror(data, wt)
            print(f"已记录关键仓库事实：{args.text}")


if __name__ == "__main__":
    main()
