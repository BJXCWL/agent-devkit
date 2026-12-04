"""Offline integration smoke test (native Windows + Git Bash). Run with: python tests/smoke.py"""
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins/devkit/scripts"))
import worker as _devkit_worker
BASH = os.environ.get("DEVKIT_BASH") or _devkit_worker.find_git_bash() or shutil.which("bash")
assert BASH and "system32" not in BASH.lower(), "需要 Git Bash，不是 WSL 的 bash：设置 DEVKIT_BASH"
catalog = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
entry, = catalog["plugins"]
plugin = ROOT / entry["source"]
assert entry["name"] == json.loads((plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["name"]
SKILLS = ("discover", "architect", "uiux", "dev", "debug", "test", "review", "taste")
pages = [plugin / "commands" / f"{n}.md" for n in ("doctor", "status", "adapt", "brief")] + \
        [plugin / "skills" / n / "SKILL.md" for n in SKILLS]
for page in pages:
    command = page.read_text(encoding="utf-8")
    assert command.startswith("---\n") and "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" in command, page
for n in SKILLS:
    head = (plugin / "skills" / n / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
    assert f"name: {n}" in head and "description:" in head and "不需要用户输入" in head

FIXTURE = """#!/usr/bin/env bash
python -I -c '
import json, os, sys
from pathlib import Path
data = "" if sys.stdin.isatty() else sys.stdin.read()
args = sys.argv[1:]
if not {"--plan", "--approval-mode", "--mode"} & set(args) and not os.environ.get("FIXTURE_FAIL"):
    Path("result.txt").write_text("example patch")
print(json.dumps([args, data, os.getcwd()]))
sys.exit(int(os.environ.get("FIXTURE_FAIL", "0")))
' "$@"
"""

AGY_MODELS = ["gemini-4-hydrogen-high", "gemini-4-hydrogen-xhigh", "gemini-4-hydrogen-medium",
              "gemini-4-neon-high", "gemini-4-neon-xhigh",
              "gemini-3.8-flash-high", "gemini-3.8-flash-medium", "claude-sonnet-4-6"]
AGY_FIXTURE = "#!/usr/bin/env bash\n" + """if [[ "$1" == models ]]; then
  [[ -n "$FIXTURE_NO_MODELS" ]] && exit 1
  echo "Fetching available models..."
""" + "".join(f"  printf '{m}\\tdisplay name\\n'\n" for m in AGY_MODELS) + """  exit 0
fi
if [[ -n "$FIXTURE_AGY_DENY" ]]; then
  echo 'jetski: no output produced — a tool required the "read_file" permission that headless mode cannot prompt for, so it was auto-denied.' >&2
  exit 0
fi
""" + FIXTURE.split("\n", 1)[1]

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    repo = root / "sample repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subdir = repo / "module"
    subdir.mkdir()
    bins = root / "bin"
    bins.mkdir()
    optional = ("agy",)
    for name in ("agent-worker", *optional):
        (bins / name).write_text(AGY_FIXTURE if name == "agy" else FIXTURE, newline="\n")
    state = root / "state/agent-devkit"
    state.mkdir(parents=True)
    (state / "pressure.json").write_text(json.dumps({"source": "fixture", "cpu": 10, "memory": 20,
                                                      "time": time.time()}))
    # Keep the real agy (PATH entry or %LOCALAPPDATA% fallback) out of the test.
    clean_path = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep) if "agy" not in p.lower())
    base = dict(os.environ, XDG_STATE_HOME=str(root / "state"), LOCALAPPDATA=str(root), PATH=clean_path,
                DEVKIT_SAMPLE='{"source": "fixture", "cpu": 10, "memory": 20}', DEVKIT_RAMP_SECONDS="0",
                AGENT_WORKER_ROOT=str(root / "runs"))
    for key in ("DEVKIT_AGY_MODEL", "DEVKIT_TASK", "DEVKIT_RESUME"):
        base.pop(key, None)
    task = "检查刷新 src/views/a.vue:12\n输入包含 $(touch OOPS) 和 ' 引号\n验收：a.test.ts 通过"
    fake_path = subprocess.run([BASH, "-c", 'cygpath -u "$1"', "_", str(bins)], capture_output=True,
                               text=True, check=True).stdout.strip()

    def run(action, data=task, cwd=subdir, enable=(), **settings):
        env = {**base, **settings}
        hidden = [n for n in optional if n not in enable]
        for name in hidden:
            (bins / name).rename(bins / (name + ".off"))
        try:
            script = f'export PATH="{fake_path}:$PATH"; exec bash "$0" "$@"'
            return subprocess.run([BASH, "-c", script, str(plugin / "scripts/worker.sh"), action],
                                  input=data, cwd=cwd, env=env, capture_output=True,
                                  encoding="utf-8", errors="replace")
        finally:
            for name in hidden:
                (bins / (name + ".off")).rename(bins / name)

    result = run("implement", DEVKIT_TASK="T-01")
    assert result.returncode == 0, result.stderr
    args, _, cwd = json.loads(result.stdout)
    assert args[:2] == ["--task", "T-01"] and Path(args[2]).resolve() == repo.resolve(), args   # 默认不带并行审查
    assert task in args[3] and "单 worker" in args[3], repr(args[3])
    args, _, _ = json.loads(run("implement", DEVKIT_TASK="T-01", DEVKIT_WITH_REVIEW="1").stdout)
    assert args[:3] == ["--task", "T-01", "--with-review"], args
    # 派工单缺「文件:行号」或缺验收：拦下；DEVKIT_BRIEF_CHECK=0 放行；DEVKIT_WITH_REVIEW=0 不带并行审查
    bad = run("implement", "把刷新修好")
    assert bad.returncode == 2 and "文件:行号" in bad.stderr and "缺少验收" in bad.stderr, bad.stderr
    # 派工单留着没定的点：拦下（执行者会零改动交回）；代码块里的问号不算
    asking = run("implement", "改 src/views/a.vue:12\n币种口径待定\n验收：a.test.ts 通过")
    assert asking.returncode == 2 and "没定的点" in asking.stderr and "币种口径待定" in asking.stderr, asking.stderr
    # 动后端的单：缺数据情况、缺完成命令拦下；写全放行
    be = "改 src/main/java/a/FooService.java:40\n验收：FooServiceTest 通过"
    backend = run("implement", be, DEVKIT_WITH_REVIEW="0")
    assert backend.returncode == 2 and "数据情况" in backend.stderr and "完成命令" in backend.stderr, backend.stderr
    ok = run("implement", be + "\n数据情况：美元单、人民币单、退回重提\n完成命令：`mvn -q test -Dtest=FooServiceTest`",
             DEVKIT_WITH_REVIEW="0")
    assert ok.returncode == 0, ok.stderr
    fenced = run("implement", "改 src/views/a.vue:12\n```\nconst ok = a ? b : c?\n```\n验收：a.test.ts 通过", DEVKIT_WITH_REVIEW="0")
    assert fenced.returncode == 0, fenced.stderr
    args, _, _ = json.loads(run("implement", "把刷新修好", DEVKIT_BRIEF_CHECK="0", DEVKIT_WITH_REVIEW="0").stdout)
    assert "--with-review" not in args, args
    assert (repo / "result.txt").read_text() == "example patch"
    assert not (repo / "OOPS").exists()

    args, _, _ = json.loads(run("implement", "按审查意见改", DEVKIT_RESUME="sid-1").stdout)
    assert args[:2] == ["--resume", "sid-1"] and args[3] == "按审查意见改", args   # 返工不查派工单、默认不起并行审查

    args, stdin, _ = json.loads(run("evidence").stdout)
    assert args[0] == "--plan" and task in args[2] and stdin == ""


    # agy 拿不到模型列表：档位交给 agy 默认（不传 --model），模型 ID 原样传
    cache = state / "agy-models.txt"
    result = run("evidence", enable=("agy",), FIXTURE_NO_MODELS="1")
    assert result.returncode == 0 and "--model" not in json.loads(result.stdout)[0], result.stdout
    assert "agy 默认模型" in result.stderr and not cache.exists(), result.stderr
    args = json.loads(run("evidence", enable=("agy",), FIXTURE_NO_MODELS="1", DEVKIT_AGY_MODEL="x-1").stdout)[0]
    assert args[-2:] == ["--model", "x-1"], args

    # 档位与模型 ID 按可用列表解析；不传 = default
    # Neon 排在列表后面也优先选它
    for want, model in [(None, "gemini-4-neon-high"), ("default", "gemini-4-neon-high"),
                        ("quick", "gemini-4-hydrogen-medium"), ("deep", "gemini-4-neon-xhigh"),
                        ("claude-sonnet-4-6", "claude-sonnet-4-6")]:
        extra = {"DEVKIT_AGY_MODEL": want} if want else {}
        result = run("evidence", enable=("agy",), **extra)
        assert result.returncode == 0, result.stderr
        args, stdin, _ = json.loads(result.stdout)
        assert args[0] == "--print" and task in args[1] and stdin == ""
        assert args[2:7] == ["--mode", "plan", "--sandbox", "--output-format", "text"], (want, args)
        assert args[7] == "--settings" and args[8].endswith("agy-readonly.json"), args
        assert args[9:] == ["--model", model], (want, args)
        assert f"查证模型：{model}" in result.stderr, result.stderr
    # 放行规则：读类工具 + 命令；不放行写文件、编辑类工具
    allow = json.loads((plugin / "scripts/agy-readonly.json").read_text(encoding="utf-8"))["permissions"]["allow"]
    assert "read_file(*)" in allow and "command(*)" in allow
    assert not [r for r in allow if "write" in r or "edit" in r or "replace" in r], allow
    # agy 被拒权限空跑（退出码 0、只在错误输出打 no output produced）：改走 agent-worker --plan
    result = run("evidence", enable=("agy",), FIXTURE_AGY_DENY="1")
    assert result.returncode == 0 and "因权限被拒" in result.stderr, result
    assert json.loads(result.stdout.strip().splitlines()[-1])[0][0] == "--plan", result.stdout
    # 查证可在非 Git 目录运行（多仓项目组根）；实现仍要求 Git 工作区
    result = run("evidence", cwd=root)
    assert result.returncode == 0 and json.loads(result.stdout)[0][0] == "--plan", result
    assert cache.read_text().split() == AGY_MODELS
    # 不在 agy models 列表里的 ID 也原样传（列表会落后，认不认由 agy 自己报）
    result = run("evidence", enable=("agy",), DEVKIT_AGY_MODEL="claude-sonnet-5-5")
    assert result.returncode == 0 and json.loads(result.stdout)[0][-2:] == ["--model", "claude-sonnet-5-5"], result
    assert not (repo / "OOPS").exists()
    doctor = run("doctor", "", enable=("agy",)).stdout
    assert "Antigravity" in doctor and "agy 档位 deep: gemini-4-neon-xhigh" in doctor, doctor

    # Gemini 额度冷却中：装了 agy 也改走 agent-worker --plan；冷却过期恢复 agy
    (root / "runs").mkdir(exist_ok=True)
    quota = root / "runs" / "_quota.json"
    quota.write_text(json.dumps({"gemini": {"until": time.time() + 3600}}))
    result = run("evidence", enable=("agy",))
    assert result.returncode == 0 and json.loads(result.stdout)[0][0] == "--plan", result
    assert "Gemini 额度用完" in result.stderr, result.stderr
    quota.write_text(json.dumps({"gemini": {"until": time.time() - 1}}))
    assert json.loads(run("evidence", enable=("agy",)).stdout)[0][0] == "--print"

    assert run("evidence", FIXTURE_FAIL="42").returncode == 42
    assert run("implement", FIXTURE_FAIL="17").returncode == 17
    assert run("implement", "   ").returncode != 0
    assert run("implement", cwd=root).returncode != 0
    assert run("unknown").returncode != 0
    doctor = run("doctor", "").stdout
    assert "Git 工作区: 就绪" in doctor and "agent-worker: 已找到" in doctor, doctor
print("PASS: plugin layout, agent-worker routing, resume, evidence fallback, literal input, workspace, failures")
