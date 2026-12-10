"""Offline integration smoke test (native Windows + Git Bash). Run with: python tests/smoke.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def find_git_bash() -> str | None:
    if os.environ.get("DEVKIT_BASH"):
        return os.environ["DEVKIT_BASH"]
    if os.name != "nt":
        return shutil.which("bash")
    git_exe = shutil.which("git")
    cands = []
    if git_exe:
        gr = Path(git_exe).resolve().parent.parent
        cands.extend([gr / "bin" / "bash.exe", gr / "usr" / "bin" / "bash.exe"])
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            cands.append(Path(base) / "Git" / "bin" / "bash.exe")
    for c in cands:
        if c.is_file():
            return str(c)
    b = shutil.which("bash")
    return b if b and "system32" not in b.lower() else None


BASH = find_git_bash()
assert BASH and "system32" not in BASH.lower(), "需要 Git Bash，不是 WSL 的 bash：设置 DEVKIT_BASH"

catalog = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
entry, = catalog["plugins"]
plugin = ROOT / entry["source"]
assert entry["name"] == json.loads((plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["name"]

SKILLS = ("discover", "architect", "uiux", "dev", "debug", "test", "review", "taste", "diagram")
COMMANDS = ("doctor", "status", "adapt", "brief")
for page in [plugin / "commands" / f"{n}.md" for n in COMMANDS] + [plugin / "skills" / n / "SKILL.md" for n in SKILLS]:
    text = page.read_text(encoding="utf-8")
    assert text.startswith("---\n"), page
    for removed in ("agent-worker", "worker.sh implement", "worker.sh evidence", "DEVKIT_AGY_MODEL", "handoff-protocol"):
        assert removed not in text, f"{page} 仍包含已移除的多模型引用 {removed!r}"

for n in SKILLS:
    head = (plugin / "skills" / n / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
    assert f"name: {n}" in head and "description:" in head and "不需要用户输入" in head, n

for page in [plugin / "commands" / f"{n}.md" for n in ("doctor", "status", "brief")] + \
            [plugin / "skills" / n / "SKILL.md" for n in ("architect", "uiux", "dev", "debug", "test", "review", "taste")]:
    assert "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" in page.read_text(encoding="utf-8"), page

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root / "sample repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subdir = repo / "module"
    subdir.mkdir()
    state = root / "state/agent-devkit"
    state.mkdir(parents=True)
    (state / "pressure.json").write_text(json.dumps({"source": "fixture", "cpu": 10, "memory": 20, "time": time.time()}))
    base = dict(os.environ, XDG_STATE_HOME=str(root / "state"),
                DEVKIT_SAMPLE='{"source": "fixture", "cpu": 10, "memory": 20}', DEVKIT_RAMP_SECONDS="0")

    def run(*args, cwd=subdir):
        return subprocess.run([BASH, str(plugin / "scripts/worker.sh"), *args],
                              cwd=cwd, env=base, capture_output=True, encoding="utf-8", errors="replace")

    doctor = run("doctor")
    assert doctor.returncode == 0 and "Git 工作区: 就绪" in doctor.stdout and "agent-worker" not in doctor.stdout, doctor.stdout + doctor.stderr

    status = run("status")
    assert status.returncode == 0 and "执行名额" in status.stdout and "远程派工" not in status.stdout, status.stdout + status.stderr

    ver = run("verify", sys.executable, "-c", "print(424242)")
    assert ver.returncode == 0 and "424242" in ver.stdout, ver.stdout + ver.stderr

    # Removed multi-model subcommands must fail cleanly with usage error
    for removed in ("implement", "evidence", "review", "unknown"):
        bad = run(removed)
        assert bad.returncode == 2, f"{removed} should exit 2, got {bad.returncode}: {bad.stderr}"

print("PASS: plugin layout, single-session skills, worker.sh doctor/status/verify, removed multi-model commands rejected")
