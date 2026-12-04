"""SessionStart hook (Claude Code only): keep Codex / Antigravity / the plugin cache in step with the checkout.

Finds the agent-devkit checkout this plugin was installed from (running from the checkout itself, or a
local-directory marketplace in ~/.claude/plugins/known_marketplaces.json) and runs
`tools/devkit.py sync --quiet --project-if-marked`. Prints nothing when nothing changed; never fails the
session (always exits 0). Not wired into other hosts on purpose: some hosts' child processes get their
writes encrypted by endpoint software, and a sync from there would spread unreadable files.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def find_checkout() -> Path | None:
    here = Path(__file__).resolve().parents[1]           # plugins/devkit
    cand = [Path(os.environ["DEVKIT_SOURCE"])] if os.environ.get("DEVKIT_SOURCE") else []
    cand.append(here.parents[1])                           # running straight from the checkout
    try:
        markets = json.loads((Path.home() / ".claude/plugins/known_marketplaces.json").read_text(encoding="utf-8"))
        cand += [Path(m["source"]["path"]) for m in markets.values()
                 if (m.get("source") or {}).get("source") == "directory" and m["source"].get("path")]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    for c in cand:
        if (c / "tools" / "devkit.py").is_file() and (c / "plugins" / "devkit" / ".claude-plugin").is_dir():
            return c
    return None


def main() -> int:
    if os.environ.get("DEVKIT_IN_WORKER") or os.environ.get("DEVKIT_SYNC") == "off":
        return 0
    try:
        sys.stdin.read()
    except Exception:
        pass
    repo = find_checkout()
    if repo is None:
        return 0
    sys.path.insert(0, str(repo / "tools"))
    try:
        import devkit  # type: ignore
        devkit.main(["sync", "--quiet", "--project-if-marked"])
    except SystemExit:
        pass
    except Exception as exc:  # a broken sync must not block the session
        print(f"devkit sync 没跑成：{exc}")
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    sys.exit(main())
