"""Before/after speed report for dispatched work, read from agent-worker's run directories.

  python speed_report.py --since 2026-12-03T18:00 [--root DIR] [--queue FILE ...] [--days 14]

Splits runs at --since into 改前 / 改后 and prints, per period: first-round implement time, rework rounds,
first-verdict pass rate, review time, self-check time, and (when --queue files are given) heavy-step queue waits.
The queue files are JSON lines with at least {"time": ISO, "waited": seconds}, as written by a project's
verify script. Nothing here is project specific.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path


def default_root() -> Path:
    env = os.environ.get("AGENT_WORKER_ROOT")
    if env:
        return Path(env)
    for cand in (Path("D:/dev/_tools/codex-runs"),
                 Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "agent-worker"):
        if cand.is_dir():
            return cand
    return Path.home() / ".local" / "state" / "agent-worker"


def ts(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(q * len(xs))) - 1))]


def fmt(xs: list[float], unit: str = "分") -> str:
    if not xs:
        return "—"
    return f"中位 {statistics.median(xs):.1f}{unit} · P90 {pct(xs, .9):.1f}{unit} · {len(xs)} 次"


def load_runs(root: Path, lo: datetime) -> list[dict]:
    out = []
    for meta in root.glob("*/meta.json"):
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        s, e = ts(m.get("started")), ts(m.get("ended"))
        if not s or s < lo:
            continue
        m["_start"], m["_min"] = s, ((e - s).total_seconds() / 60 if e else None)
        run = meta.parent
        chk, last = run / "check.log", run / "last.md"
        if chk.exists() and last.exists():
            m["_check_min"] = max(0.0, (chk.stat().st_mtime - last.stat().st_mtime) / 60)
        out.append(m)
    return out


def load_verdicts(root: Path, lo: datetime) -> dict[tuple, list[tuple[datetime, str]]]:
    by: dict[tuple, list] = collections.defaultdict(list)
    p = root / "_verdicts.jsonl"
    if not p.exists():
        return by
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            v = json.loads(line)
        except ValueError:
            continue
        t = ts(v.get("time"))
        if t and t >= lo and v.get("task"):
            by[(v.get("claude_session") or "", v["task"])].append((t, v.get("verdict") or ""))
    return by


def load_queue(files: list[str], lo: datetime) -> list[tuple[datetime, float]]:
    out = []
    for f in files:
        try:
            lines = Path(f).read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                q = json.loads(line)
            except ValueError:
                continue
            t = ts(q.get("time"))
            if t and t >= lo and not q.get("executor"):
                out.append((t, float(q.get("waited") or 0)))
    return out


def period_lines(runs, verdicts, queue) -> list[str]:
    new = [m["_min"] for m in runs if m.get("mode") == "new" and m.get("exit_code") == 0 and m["_min"] is not None]
    review = [m["_min"] for m in runs if m.get("mode") == "review" and m.get("exit_code") == 0 and m["_min"] is not None]
    check = [m["_check_min"] for m in runs if m.get("mode") in ("new", "resume") and "_check_min" in m]
    resumes = collections.Counter((m.get("claude_session") or "", m.get("task")) for m in runs
                                  if m.get("mode") == "resume" and m.get("task"))
    tasks = {(m.get("claude_session") or "", m.get("task")) for m in runs if m.get("mode") == "new" and m.get("task")}
    firsts = [sorted(v)[0][1] for v in verdicts.values()]
    lines = [
        f"  写代码首轮   {fmt(new)}",
        f"  自检         {fmt(check)}",
        f"  审查         {fmt(review)}",
    ]
    if tasks:
        avg = sum(resumes.get(k, 0) for k in tasks) / len(tasks)
        lines.append(f"  返工轮数     平均 {avg:.1f} 轮/任务 · {len(tasks)} 个任务")
    if firsts:
        ok = sum(1 for v in firsts if v.startswith("通过"))
        lines.append(f"  一次通过率   {ok * 100 // len(firsts)}%（首次审核结论 {ok}/{len(firsts)}）")
    if queue:
        waited = [w for _, w in queue]
        hit = [w / 60 for w in waited if w > 0]
        lines.append(f"  重型步骤排队 {len(hit)}/{len(waited)} 次要等 · 等的那些 {fmt(hit)}")
    return lines


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="speed_report.py")
    ap.add_argument("--since", required=True, help="分界时间（ISO），之前算改前、之后算改后")
    ap.add_argument("--days", type=int, default=14, help="改前取分界前多少天（默认 14）")
    ap.add_argument("--root", default="")
    ap.add_argument("--queue", action="append", default=[])
    ns = ap.parse_args(argv)
    cut = ts(ns.since)
    if not cut:
        print("--since 要写成 2026-12-03T18:00 这种格式", file=sys.stderr)
        return 2
    root = Path(ns.root) if ns.root else default_root()
    lo = cut - timedelta(days=ns.days)
    runs, verdicts, queue = load_runs(root, lo), load_verdicts(root, lo), load_queue(ns.queue, lo)
    for name, keep in (("改前", lambda t: t < cut), ("改后", lambda t: t >= cut)):
        r = [m for m in runs if keep(m["_start"])]
        v = {k: x for k, x in verdicts.items() if keep(sorted(x)[0][0])}
        q = [x for x in queue if keep(x[0])]
        span = f"{lo:%m-%d %H:%M} 起" if name == "改前" else f"{cut:%m-%d %H:%M} 起"
        print(f"{name}（{span}，派工 {len(r)} 次）")
        print("\n".join(period_lines(r, v, q)) if r or q else "  还没有数据")
    return 0


if __name__ == "__main__":
    sys.exit(main())
