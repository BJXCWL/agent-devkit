"""agent-worker 执行者路由的离线测试（不调模型）：python -X utf8 tests/route_test.py

用假的 kimi / ocr / agy / 口令库，固定 Codex 用量读数，临时运行目录，不碰看板目录。
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import hashlib
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/devkit/scripts"))
import worker as _devkit_worker
BIN = Path(os.environ.get("AW_BIN") or Path.home() / ".local/bin")   # AW_BIN 指向暂存目录时先测新版再上线
WORKER = BIN / "agent-worker"
ROUTE = BIN / "agent-worker-route.py"
LIVE_REG = json.loads((BIN / "agent-worker.json").read_text(encoding="utf-8"))
SETTINGS = Path.home() / ".claude/settings.json"
SETTINGS_HASH = hashlib.sha256(SETTINGS.read_bytes()).hexdigest() if SETTINGS.exists() else None
BASH = os.environ.get("DEVKIT_BASH") or _devkit_worker.find_git_bash() or shutil.which("bash")
assert WORKER.exists() and ROUTE.exists(), "没找到 ~/.local/bin/agent-worker"

FAKE_KIMI = """#!/usr/bin/env bash
echo "$@ home=$KIMI_CODE_HOME key=${DEEPSEEK_API_KEY:+set}" > "$FAKE_ARGS"
printf '%s' "$2" > "$FAKE_PROMPT"
case "$KIMI_CODE_HOME" in *ds-home*) FAKE_KIMI_QUOTA="";; esac   # 额度报错只模拟 Kimi 账号，不波及 DeepSeek
if [ -n "$FAKE_KIMI_QUOTA" ]; then sid=kimi-sess-2; else sid=kimi-sess; fi
case "$KIMI_CODE_HOME" in *ds-home*) sid=ds-sess;; esac
echo "{\\"type\\":\\"session\\",\\"session_id\\":\\"$sid\\"}"
[ -z "$FAKE_SLEEP" ] || sleep "$FAKE_SLEEP"
# 写代码时真改一个文件（零改动交回会判退出码 8）；方案 / 审查只读不写。FAKE_WRITE 给定内容，便于测指纹缓存
case "$2" in *你是独立*) ;; *) if [ -n "$FAKE_WRITE" ]; then printf '%s' "$FAKE_WRITE" > work.txt; else echo "$$-$RANDOM" >> work.txt; fi;; esac
[ -z "$FAKE_COMMIT" ] || { echo c > committed.txt; git add committed.txt; git -c user.email=t@t -c user.name=t commit -qm c; }
if [ -n "$FAKE_KIMI_QUOTA" ]; then
  echo 'half done' > half.txt
  echo '{"role":"assistant","content":[{"type":"text","text":"已改完 half.txt 的前半部分，正准备写测试"}]}'
  echo 'error: Your current subscription does not have access to Kimi Code. Upgrade your plan' >&2
  exit 1
fi
echo '{"role":"assistant","content":[{"type":"text","text":"kimi 交回"}]}'
"""
FAKE_OCR = """#!/usr/bin/env bash
echo "$@" > "$FAKE_ARGS"
out=""; rp=""; while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; [ "$1" = --repo ] && rp="$2"; shift; done
[ -z "$FAKE_OCR_WRITE" ] || echo x > ocr-wrote.txt
[ -z "$FAKE_OCR_PEEK" ] || { echo "repo=$rp"; cat "$rp/tracked.txt" "$rp/new.txt"; } > "$FAKE_OCR_PEEK"
[ -z "$FAKE_MAIN_WRITE" ] || echo concurrent >> "$FAKE_MAIN_WRITE"
printf 'Review complete: 1 finding(s)\\nsession id: ocr-sess-1234\\n' > "$out"
"""
FAKE_AGY = """#!/usr/bin/env bash
if [ "$1" = models ]; then printf 'gemini-4-neon-high\\tx\\ngemini-4-hydrogen-medium\\tx\\n'; exit 0; fi
printf '%s' "$2" > "$FAKE_PROMPT"
[ -z "$FAKE_AGY_SLEEP" ] || sleep "$FAKE_AGY_SLEEP"
case "$2" in *你是独立*) ;; *) echo "$$-$RANDOM" >> work.txt;; esac
if [ -n "$FAKE_AGY_QUOTA" ]; then
  echo 'half done' > half.txt
  echo '{"response":"已改完 half.txt 的前半部分，正准备写测试","conversation_id":"agy-sess-2","status":"FAILED"}'
  echo 'error: RESOURCE_EXHAUSTED: Individual quota reached. Resets in 2h' >&2
  exit 1
fi
echo '{"response":"agy 交回","conversation_id":"agy-sess","status":"SUCCESS"}'
"""
FAKE_VAULT = """import os, subprocess, sys
a = sys.argv[1:]; i = a.index('--')
env = dict(os.environ)
for pair in a[1:i]:
    env[pair.split('=', 1)[1]] = 'fake-key'
sys.exit(subprocess.call([os.environ['FAKE_BASH']] + a[i + 1:], env=env))
"""

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    fakes = {}
    for name, body in (("kimi", FAKE_KIMI), ("ocr", FAKE_OCR), ("agy", FAKE_AGY)):
        p = t / name
        p.write_text(body, newline="\n")
        fakes[name] = p.as_posix()
    (t / "vault.py").write_text(FAKE_VAULT)
    # 线上清单的顺序会随额度调整；交接、换人机制用一份固定四家顺序的清单测，与线上顺序无关
    tbin = t / "bin"
    tbin.mkdir()
    shutil.copy(WORKER, tbin / "agent-worker")
    shutil.copy(ROUTE, tbin / "agent-worker-route.py")
    reg = {**LIVE_REG, "fallback": ["gemini", "kimi", "deepseek"], "plan_fallback": ["gemini", "kimi", "deepseek"],
           "review_fallback": ["gemini", "kimi", "deepseek"]}
    (tbin / "agent-worker.json").write_text(json.dumps(reg, ensure_ascii=False), encoding="utf-8")
    WORKER, ROUTE = tbin / "agent-worker", tbin / "agent-worker-route.py"
    repo = t / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    root = t / "runs"
    root.mkdir()
    args_file = t / "args.txt"
    base = dict(os.environ, AGENT_WORKER_ROOT=root.as_posix(), CW_KIMI=fakes["kimi"], CW_OCR=fakes["ocr"],
                CW_AGY=fakes["agy"], CW_DEEPSEEK_HOME=(t / "ds-home").as_posix(), CW_VAULT=(t / "vault.py").as_posix(),
                CW_DEEPSEEK_READY="1", FAKE_ARGS=args_file.as_posix(), FAKE_BASH=BASH,
                FAKE_PROMPT=(t / "prompt.txt").as_posix())
    prompt_file = t / "prompt.txt"
    for k in ("CW_FORCE_EXECUTOR", "CW_RETRY", "CW_EXCLUDE_EXECUTORS", "CW_FORCE_REASON",
              "ANTIGRAVITY_CONVERSATION_ID", "DEVKIT_PLATFORM", "CW_HOST_PLATFORM", "DEVKIT_IN_WORKER"):
        base.pop(k, None)

    def route(*a, used=None, **env):
        e = {**base, **env}
        if used is not None:
            e["CW_TEST_CODEX_USED"] = str(used)
        r = subprocess.run(["python", str(ROUTE), *a], capture_output=True, text=True, encoding="utf-8", env=e)
        return r.returncode, r.stdout.strip()

    def pick(mode, used, want="", executor="auto", **env):
        rc, out = route("pick", mode, want, "", "", str(root), executor, used=used, **env)
        return rc, out.split("\t")

    def worker(*a, used=50, **env):
        e = {**base, "CW_TEST_CODEX_USED": str(used), **env}
        return subprocess.run([BASH, str(WORKER), *a], capture_output=True, text=True, encoding="utf-8", env=e)

    (root / "_agy-models.txt").write_text("gemini-4-neon-high\ngemini-4-neon-xhigh\ngemini-4-hydrogen-medium\n", encoding="utf-8")
    # ---- 选执行者（优先 Codex + Gemini）----
    assert pick("new", 50)[1][0] == "codex"
    assert pick("new", 95)[1][:2] == ["gemini", "gemini-4-neon-high"]
    assert pick("plan", 80)[1][:2] == ["gemini", "gemini-4-neon-high"]
    assert pick("review", 30)[1][0] == "codex", "审查不再默认交给 OCR，按 Codex 用量选"
    assert pick("review", 80)[1][:2] == ["gemini", "gemini-4-neon-high"]
    assert pick("review", 30, executor="ocr")[1][0] == "ocr", "指定时仍可用 OCR"
    for tier in ("", "quick", "default", "deep", "visual"):   # DeepSeek 只用 V4.1 Flash
        assert pick("new", 50, tier, "deepseek")[1][1] == "deepseek-flash", tier
    assert pick("new", 50, "kimi-code/k3")[1][:2] == ["kimi", "kimi-code/k3"]
    rc, out = pick("plan", 50, executor="ocr")
    assert rc == 2 and "只做审查" in out[0]

    # ---- 冷却与换人（测试清单顺序 Codex → Gemini → Kimi → DeepSeek）----
    route("mark", str(root), "gemini", "Individual quota reached. Resets in 100h30m")
    q = json.loads((root / "_quota.json").read_text(encoding="utf-8"))
    assert q["gemini"]["until"] > time.time() + 100 * 3600, "按报错里的倒计时冷却"
    assert pick("new", 95)[1][0] == "kimi"
    assert pick("plan", 80)[1][0] == "kimi"
    route("mark", str(root), "kimi", "Your current subscription does not have access to Kimi Code. Upgrade your plan")
    q = json.loads((root / "_quota.json").read_text(encoding="utf-8"))
    assert q["kimi"]["until"] > time.time() + 80000, "没订阅要冷却一天"
    assert pick("new", 95)[1][0] == "deepseek"
    assert route("next", "new", str(root), used=95)[1] == "deepseek"
    route("mark", str(root), "deepseek", "x")
    assert pick("new", 95)[1][0] == "codex", "都在冷却时仍派 Codex"
    (root / "_quota.json").unlink()

    for text in ("auth.login_required", "provider managed:kimi-code has no credential configured",
                 "Insufficient Balance", "余额不足", "does not have access to Kimi Code", "RESOURCE_EXHAUSTED"):
        f = t / "e.log"
        f.write_text(text, encoding="utf-8")
        assert route("quota-error", str(f))[0] == 0, text
    f.write_text("NullPointerException at line 3", encoding="utf-8")
    assert route("quota-error", str(f))[0] == 1

    # ---- 整条派活链路 ----
    r = worker("--executor", "kimi", "--task", "T-01", str(repo), "任务")
    assert r.returncode == 0 and "kimi 交回" in r.stdout and "会话ID: kimi-sess" in r.stdout, r.stdout + r.stderr
    assert "--plan" not in args_file.read_text()
    r = worker("--executor", "kimi", "--plan", str(repo), "方案")
    assert r.returncode == 0 and "--plan" not in args_file.read_text(), "kimi -p 不能带 --plan"
    r = worker("--resume", "kimi-sess", str(repo), "返工")
    assert r.returncode == 0 and "-S kimi-sess" in args_file.read_text()

    r = worker("--executor", "ocr", "--review", str(repo), "关注点", used=30)
    a = args_file.read_text()
    assert r.returncode == 0 and "执行者 ocr" in r.stdout and "Review complete" in r.stdout, r.stdout + r.stderr
    assert "--audience agent" in a and "-b 关注点" in a and "会话ID: ocr-sess-1234" in r.stdout

    r = worker("--executor", "deepseek", "--task", "T-02", str(repo), "写代码")
    a = args_file.read_text()
    assert r.returncode == 0 and "kimi 交回" in r.stdout and "会话ID: ds-sess" in r.stdout, r.stdout + r.stderr
    assert "-m deepseek/deepseek-flash" in a and "key=set" in a and "ds-home" in a, "DeepSeek 走 Kimi Code 专用配置目录"
    assert a.startswith("-p ") and "--bare" not in a and "--dangerously-skip-permissions" not in a, "不能用 Claude Code"
    r = worker("--resume", "ds-sess", str(repo), "返工")
    a = args_file.read_text()
    assert r.returncode == 0 and "-S ds-sess" in a and "ds-home" in a and "执行者 deepseek" in r.stdout

    metas = [json.loads(p.read_text(encoding="utf-8")) for p in root.glob("*/meta.json")]
    assert {m["executor"] for m in metas} == {"kimi", "ocr", "deepseek"}
    assert all(m["status"] == "done" for m in metas)

    # ---- 交接 1：Gemini 写到一半报额度用完 → 交接单交给 Kimi 在原改动上接着做 ----
    r = worker("--task", "T-09", str(repo), "实现 half.txt 并补测试", used=95, FAKE_AGY_QUOTA="1")
    p = prompt_file.read_text(encoding="utf-8")
    assert r.returncode == 0 and "执行者 kimi" in r.stdout and "交接自" in r.stdout, r.stdout + r.stderr
    assert "# 交接：接手中断的任务 T-09" in p and "实现 half.txt 并补测试" in p, p
    assert "half.txt" in p.split("## 工作区现状")[1], "交接单要列出前任留下的改动"
    assert "正准备写测试" in p, "交接单要带前任最后的进展"
    assert "不要从头重做" in p and "你补做的" in p
    handed = [m for m in (json.loads(x.read_text(encoding="utf-8")) for x in root.glob("*/meta.json")) if m.get("task") == "T-09"]
    assert {(m["executor"], m["status"]) for m in handed} == {("gemini", "failed"), ("kimi", "done")}
    assert any(m.get("handover_from") for m in handed)

    # ---- 交接 2：返工时原执行者 Kimi 在冷却 → 带上没做的返工意见交给 DeepSeek ----
    route("mark", str(root), "kimi", "Upgrade your plan")
    r = worker("--task", "T-09", "--resume", "kimi-sess", str(repo), "把 half.txt 改成 full", used=95)
    p = prompt_file.read_text(encoding="utf-8")
    assert r.returncode == 0 and "执行者 deepseek" in r.stdout and "交接自" in r.stdout, r.stdout + r.stderr
    assert "中断时正要执行的返工意见" in p and "把 half.txt 改成 full" in p, p
    assert "## 原任务\n实现 half.txt 并补测试" in p, "嵌套交接要取回最初的原任务"

    # ---- 交接 3：都在冷却 → 只写交接单，退出 75，给出恢复命令 ----
    route("mark", str(root), "deepseek", "Insufficient Balance")
    route("mark", str(root), "codex", "usage limit")   # 否则 Codex 还剩额度时会把它当最后的接手人
    r = worker("--task", "T-09", "--resume", "ds-sess", str(repo), "再补一个用例", used=95)
    assert r.returncode == 75 and "--handover" in r.stderr, r.stdout + r.stderr
    sheet = r.stderr.split("交接单：")[1].split()[0]
    assert "再补一个用例" in Path(sheet).read_text(encoding="utf-8")
    (root / "_quota.json").unlink()
    r = worker("--task", "T-09", "--handover", sheet, str(repo), used=95)
    assert r.returncode == 0 and "执行者 gemini" in r.stdout and "再补一个用例" in prompt_file.read_text(encoding="utf-8"), r.stdout + r.stderr

    # ---- 清单：「厂商/模型」写法、认不出的模型、找不到记录的续做 ----
    assert pick("new", 50, "deepseek/deepseek-flash")[1][0] == "deepseek"
    rc, out = pick("new", 50, "no-such-model-9")
    assert rc == 2 and "model_prefixes" in out[0], out
    rc, o = route("pick", "resume", "", "", "sess-unknown", str(root), "auto")
    assert rc == 2 and "--executor" in o, o

    # ---- 报错识别只看报错部分 ----
    ev = t / "ev.jsonl"
    ev.write_text('{"role":"assistant","content":[{"type":"text","text":"接口返回 429 rate limit 时重试"}]}' + "\n", encoding="utf-8")
    (t / "empty.log").write_text("", encoding="utf-8")
    assert route("quota-error", str(t / "empty.log"), str(ev))[0] == 1, "模型正文里的 429 不算额度用完"
    ev.write_text('{"type":"error","message":"429 Too Many Requests: usage limit reached"}' + "\n", encoding="utf-8")
    assert route("quota-error", str(t / "empty.log"), str(ev))[0] == 0
    f.write_text("Error: connect ECONNREFUSED 127.0.0.1:3425", encoding="utf-8")
    assert route("quota-error", str(f))[0] == 3, "连不上单独算，不冷却"

    # ---- 并发标记冷却不丢 ----
    procs = [subprocess.Popen(["python", str(ROUTE), "mark", str(root), w, "usage limit"], env=base)
             for w in ("kimi", "deepseek", "gemini", "ocr", "codex")]
    for pr in procs:
        pr.wait()
    q = json.loads((root / "_quota.json").read_text(encoding="utf-8"))
    assert set(q) == {"kimi", "deepseek", "gemini", "ocr", "codex"}, q
    (root / "_quota.json").unlink()

    # ---- 审核结论加锁追加 ----
    r = worker("--verdict", "T-09", "通过", "说明 \" 引号")
    assert r.returncode == 0, r.stderr
    v = [json.loads(x) for x in (root / "_verdicts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert v[-1]["task"] == "T-09" and v[-1]["note"] == '说明 " 引号'

    # ---- 只读：审查期间工作区被改 → 作废，退出码 3 ----
    r = worker("--executor", "ocr", "--review", str(repo), used=30, FAKE_OCR_WRITE="1")
    assert r.returncode == 3 and "作废" in r.stderr, r.stdout + r.stderr
    m = max((json.loads(x.read_text(encoding="utf-8")) for x in root.glob("*/meta.json")), key=lambda m: m["started"])
    assert m.get("readonly_violation") and m["status"] == "failed", m
    (repo / "ocr-wrote.txt").unlink()
    r = worker("--executor", "ocr", "--review", str(repo), used=30)
    assert r.returncode == 0, "没改文件的审查照常通过"

    # ---- 审查快照：审查期间别的会话改原工作树，不再作废；快照内容 = HEAD + 未提交改动 + 未跟踪文件 ----
    srepo = t / "srepo"
    srepo.mkdir()
    g = lambda *a: subprocess.run(["git", "-C", str(srepo), *a], check=True, capture_output=True)
    g("init", "-q"); (srepo / "tracked.txt").write_text("v1\n"); g("add", "."); g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    (srepo / "tracked.txt").write_text("v2-uncommitted\n"); (srepo / "new.txt").write_text("untracked\n")
    peek = t / "peek.txt"
    r = worker("--executor", "ocr", "--review", str(srepo), used=30,
               FAKE_OCR_PEEK=peek.as_posix(), FAKE_MAIN_WRITE=(srepo / "tracked.txt").as_posix())
    seen = peek.read_text()
    assert r.returncode == 0 and "审查快照" in r.stderr and "作废" not in r.stderr, r.stdout + r.stderr
    assert "v2-uncommitted" in seen and "untracked" in seen and "_snap" in seen, seen
    assert (srepo / "tracked.txt").read_text() == "v2-uncommitted\nconcurrent\n", "原工作树的改动原样保留"
    wl = subprocess.run(["git", "-C", str(srepo), "worktree", "list"], capture_output=True, text=True).stdout
    assert "_snap" not in wl and not any((root / "_snap").iterdir()), "审查完快照要清掉：" + wl
    r = worker("--executor", "ocr", "--review", str(srepo), used=30, FAKE_OCR_WRITE="1")
    assert r.returncode == 3 and "作废" in r.stderr, "执行者自己在快照里写文件仍判作废"
    r = worker("--executor", "ocr", "--review", str(srepo), used=30, DEVKIT_REVIEW_SNAPSHOT="0",
               FAKE_MAIN_WRITE=(srepo / "tracked.txt").as_posix())
    assert r.returncode == 3, "关掉快照时照旧按原工作树判"

    # ---- 并行审查：交回后审查与自检同时跑，结果附在交回末尾；执行者期间带 DEVKIT_IN_EXECUTOR，自检不带 ----
    envlog = t / "check-env.txt"
    slow_check = f"echo in_executor=${{DEVKIT_IN_EXECUTOR:-0}} > '{envlog.as_posix()}'; sleep 3"
    r = worker("--executor", "kimi", "--with-review", "--task", "T-20", str(srepo), "写代码", used=30,
               DEVKIT_CHECK=slow_check, CW_REVIEW_EXECUTOR="ocr", FAKE_OCR_PEEK=peek.as_posix())
    assert r.returncode == 0 and "自检: 通过" in r.stdout and "---- 独立审查" in r.stdout and "Review complete" in r.stdout, r.stdout + r.stderr
    assert "in_executor=0" in envlog.read_text(), "自检不能继承执行者模式"
    assert "执行者 ocr" in r.stdout.split("---- 独立审查")[1], "审查结果附在交回末尾"
    runs20 = [json.loads(x.read_text(encoding="utf-8")) for x in root.glob("*/meta.json")]
    assert any(m["mode"] == "review" and m.get("task") == "T-20" for m in runs20), "并行审查要留派工记录"
    r = worker("--executor", "kimi", "--task", "T-21", str(srepo), "写代码", used=30, DEVKIT_CHECK="-")
    assert "---- 独立审查" not in r.stdout, "不加 --with-review 不起审查"
    start = subprocess.run(["git", "-C", str(srepo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    r = worker("--executor", "kimi", "--with-review", "--task", "T-22", str(srepo), "写代码", used=30,
               DEVKIT_CHECK="-", CW_REVIEW_EXECUTOR="ocr", FAKE_COMMIT="1")
    assert r.returncode == 0 and "---- 独立审查" in r.stdout, r.stdout + r.stderr
    assert f"--from {start}" in args_file.read_text(), "执行者自己提交了，审查要从派工前的版本审起"

    # ---- 自检闸门：交回后跑项目检查，没过把输出交回原会话接着修 ----
    once = "if [ -f fixed.flag ]; then echo ok; else touch fixed.flag; echo 缺少某某用例; exit 1; fi"
    r = worker("--executor", "kimi", "--task", "T-12", str(repo), "写代码", DEVKIT_CHECK=once)
    assert r.returncode == 0 and "自检: 通过" in r.stdout and "自动返工 1 轮" in r.stdout, r.stdout + r.stderr
    assert "-S kimi-sess" in args_file.read_text() and "缺少某某用例" in prompt_file.read_text(encoding="utf-8"), "返工要带检查输出回原会话"
    runs12 = [json.loads(x.read_text(encoding="utf-8")) for x in root.glob("*/meta.json")]
    runs12 = [m for m in runs12 if m.get("task") == "T-12"]
    assert sorted((m["mode"], m.get("check")) for m in runs12) == [("new", "没过"), ("resume", "通过")], runs12
    (repo / "fixed.flag").unlink()
    r = worker("--executor", "kimi", "--task", "T-13", str(repo), "写代码", DEVKIT_CHECK="echo 编译失败; exit 1")
    assert r.returncode == 5 and "自检: 没过" in r.stdout and "自动返工 2 轮" in r.stdout, r.stdout + r.stderr
    assert sum(1 for x in root.glob("*/meta.json") if json.loads(x.read_text(encoding="utf-8")).get("task") == "T-13") == 3
    # 自检退出码 75 = 环境问题：不退回执行者返工，交回「自检: 环境问题」、退出码 6
    r = worker("--executor", "kimi", "--task", "T-14", str(repo), "写代码", DEVKIT_CHECK="echo mvnd 常驻进程崩; exit 75")
    assert r.returncode == 6 and "自检: 环境问题" in r.stdout and "自动返工" not in r.stdout, r.stdout + r.stderr
    assert sum(1 for x in root.glob("*/meta.json") if json.loads(x.read_text(encoding="utf-8")).get("task") == "T-14") == 1
    (t / ".devkit-check").write_text("# 注释行\r\necho 项目自检; exit 0\r\n", encoding="utf-8")
    r = worker("--executor", "kimi", str(repo), "写代码")
    assert r.returncode == 0 and "自检: 通过（echo 项目自检; exit 0）" in r.stdout, r.stdout + r.stderr
    r = worker("--executor", "kimi", str(repo), "写代码", DEVKIT_CHECK="-")
    assert r.returncode == 0 and "自检" not in r.stdout, "DEVKIT_CHECK=- 关闭"
    r = worker("--executor", "kimi", "--plan", str(repo), "方案")
    assert "自检" not in r.stdout, "只读任务不跑自检"
    (t / ".devkit-check").unlink()

    # ---- 超时：写代码留交接单；只读方案 auto 超时不标冷却、自动换下一个执行者重派 ----
    t0 = time.time()
    r = worker("--executor", "kimi", "--task", "T-10", str(repo), "慢任务", CW_TIMEOUT="1", FAKE_SLEEP="60")
    assert r.returncode == 124 and "没做完" in r.stderr and "handover.md" in r.stderr, r.stdout + r.stderr
    assert time.time() - t0 < 45, "超时后要及时结束"

    route("mark", str(root), "kimi", "Upgrade your plan")
    r = worker("--plan", "--task", "T-11", str(repo), "架构方案", used=80, CW_TIMEOUT="8", FAKE_AGY_SLEEP="60")
    assert r.returncode == 0 and "执行者 deepseek" in r.stdout and "kimi 交回" in r.stdout, r.stdout + r.stderr
    q = json.loads((root / "_quota.json").read_text(encoding="utf-8"))
    assert "gemini" not in q, "超时不应误标 Gemini 永久冷却"
    plan_runs = [m for m in (json.loads(x.read_text(encoding="utf-8")) for x in root.glob("*/meta.json")) if m.get("task") == "T-11"]
    assert {(m["executor"], m["status"]) for m in plan_runs} == {("gemini", "failed"), ("deepseek", "done")}, plan_runs
    assert any("超时" in m.get("route_note", "") for m in plan_runs if m["executor"] == "deepseek"), plan_runs
    (root / "_quota.json").unlink()

    # ---- 长任务改走文件 ----
    long_task = "长任务" + "字" * 21000
    r = worker("--executor", "kimi", str(repo), long_task)
    a = args_file.read_text(encoding="utf-8")
    assert r.returncode == 0 and "--add-dir" in a and "先完整读完这个文件" in a and len(a) < 2000, a[:300]

    # ---- 守约：跑完整套测试 Claude Code 的 settings.json 一字未改 ----
    if SETTINGS_HASH:
        assert hashlib.sha256(SETTINGS.read_bytes()).hexdigest() == SETTINGS_HASH, "settings.json 被改了"

    # ---- 线上清单：写代码只派 Codex（不换人）；方案 / 审查让出时只交给 Gemini ----
    assert LIVE_REG["fallback"] == [], ("fallback", LIVE_REG["fallback"])
    for k in ("plan_fallback", "review_fallback"):
        assert LIVE_REG[k] == ["gemini"], (k, LIVE_REG[k])

    # ---- Antigravity 宿主策略：只能派 Codex，严禁 Claude/Gemini，满额退 75 ----
    rc, out = pick("new", 50, executor="auto", DEVKIT_PLATFORM="antigravity")
    assert rc == 0 and out[0] == "codex", (rc, out)
    rc, out = pick("new", 95, executor="auto", DEVKIT_PLATFORM="antigravity")
    assert rc == 75 and "禁止回落" in out[0], (rc, out)
    for bad_ex in ("claude", "gemini", "kimi"):
        rc, out = pick("new", 50, executor=bad_ex, DEVKIT_PLATFORM="antigravity")
        assert rc == 2 and "只能派给 Codex" in out[0], (bad_ex, rc, out)
    for bad_mod in ("claude-sonnet-5-5", "gemini-4-neon-high"):
        rc, out = pick("new", 50, want=bad_mod, executor="auto", DEVKIT_PLATFORM="antigravity")
        assert rc == 2 and "只能派给 Codex" in out[0], (bad_mod, rc, out)
    assert route("next", "new", str(root), "codex", used=50, DEVKIT_PLATFORM="antigravity")[1] == ""

    # ---- review/plan 优先选用更快的 medium 档（Codex sol/medium；Gemini neon-medium）----
    assert pick("review", 30)[1][0] == "codex" and pick("review", 30)[1][2] == "medium"
    assert pick("plan", 30)[1][0] == "codex" and pick("plan", 30)[1][2] == "medium"
    (root / "_agy-models.txt").write_text("gemini-4-neon-high\ngemini-4-neon-medium\ngemini-4-hydrogen-medium\n", encoding="utf-8")
    assert pick("review", 80)[1][:2] == ["gemini", "gemini-4-neon-medium"]
    assert pick("plan", 80)[1][:2] == ["gemini", "gemini-4-neon-medium"]

    # ---- 自检返工提示不得要求执行者内部重跑整套自检命令 ----
    fp_a = route("fingerprint", str(repo))[1]
    probe_f = repo / "fp-probe.txt"
    probe_f.write_text("v1", encoding="utf-8")
    fp_b = route("fingerprint", str(repo))[1]
    assert fp_b != fp_a, "新增文件应改变指纹"
    probe_f.write_text("v2", encoding="utf-8")
    fp_c = route("fingerprint", str(repo))[1]
    assert fp_c != fp_b, "修改文件内容应改变指纹"
    probe_f.unlink()
    fp_d = route("fingerprint", str(repo))[1]
    assert fp_d == fp_a, "删回原状应恢复原指纹"

    # ---- .devkit-check 工作树指纹缓存复用（同指纹秒级跳过，改文件后失效重跑）----
    hit_log = t / "gate-hits.txt"
    gate_cmd = f"echo hit >> '{hit_log.as_posix()}'"
    r1 = worker("--executor", "kimi", str(repo), "写代码", DEVKIT_CHECK=gate_cmd, FAKE_WRITE="cache-v1")
    assert r1.returncode == 0 and "自检: 通过（" in r1.stdout and "指纹缓存复用" not in r1.stdout, r1.stdout + r1.stderr
    (repo / "work.txt").unlink()   # 执行者再写出同样内容：交回版本与上次自检通过的版本一致
    r2 = worker("--executor", "kimi", str(repo), "写代码", DEVKIT_CHECK=gate_cmd, FAKE_WRITE="cache-v1")
    assert r2.returncode == 0 and "指纹缓存复用" in r2.stdout, r2.stdout + r2.stderr
    assert len(hit_log.read_text(encoding="utf-8").splitlines()) == 1, "同指纹二次应跳过重跑"
    (repo / "changed-after-cache.txt").write_text("v2", encoding="utf-8")
    r3 = worker("--executor", "kimi", str(repo), "写代码", DEVKIT_CHECK=gate_cmd)
    assert r3.returncode == 0 and "指纹缓存复用" not in r3.stdout, r3.stdout + r3.stderr
    assert len(hit_log.read_text(encoding="utf-8").splitlines()) == 2, "文件变动后缓存应失效"

    # ---- 僵尸 running 记录自动清理 ----
    stale_run = root / "20260101-000000-new-stale-999999"
    stale_run.mkdir()
    (stale_run / "meta.json").write_text(json.dumps({"status": "running", "pid": 999999, "started": "2026-01-01T00:00:00"}), encoding="utf-8")
    rc, cleaned = route("cleanup", str(root))
    assert rc == 0 and cleaned == "1", (rc, cleaned)
    assert json.loads((stale_run / "meta.json").read_text(encoding="utf-8"))["status"] == "aborted"

print("PASS: 选执行者、DeepSeek 只用 Flash、冷却与换人、额度报错识别、kimi/ocr/deepseek 派活与续做、额度用完中途交接、清单、报错识别、并发加锁、只读作废、自检闸门、指纹缓存、Antigravity只派Codex、僵尸清理、超时、长任务走文件、线上清单、settings.json 未改")
