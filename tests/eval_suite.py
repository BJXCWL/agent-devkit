"""12-Factor Golden Evaluation & Hygiene Suite for claude-devkit (offline, stdlib-only).

Verifies four harness invariants on every change:
  1. Progressive Disclosure Budget Gate: valid hooks.json schema, concise L1 descriptions with
     positive & negative triggers, and strict L2 line/char ceilings across all 8 skills.
  2. Deterministic Effect-Boundary Guard Matrix (`guard.py` / `guard.sh`): 100% block rate on
     destructive Git/FS commands, protected files, and high-RAM raw builds; 0% false positives
     on heredoc task briefs, `worker.sh verify`, and safe Git operations.
  3. Fresh-Context Task Ledger (`ledger.py` / `worker.sh ledger`): cross-worktree shared state,
     `.devkit/tasks.md` mirror, clean `git status` & `git ls-files --others --exclude-standard`
     via `.git/info/exclude`, Compound Codify rework trigger, and <=25-line Resume Capsule.
  4. Public Repository Hygiene Gate: zero private keys, local machine paths, or personal/corp
     identifiers in any Git-tracked file.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "devkit"
GUARD_PY = PLUGIN / "scripts" / "guard.py"
GUARD_SH = PLUGIN / "scripts" / "guard.sh"
WORKER_SH = PLUGIN / "scripts" / "worker.sh"
BASH = os.environ.get("DEVKIT_BASH") or shutil.which("bash")
PY = sys.executable

MAX_SKILL_BODY_LINES = 80
MAX_SKILL_BODY_CHARS = 6500


def test_progressive_disclosure_and_hooks_schema() -> None:
    # 1. Strict Claude Code hooks/hooks.json schema validation
    hooks_file = PLUGIN / "hooks" / "hooks.json"
    assert hooks_file.exists(), "缺少 plugins/devkit/hooks/hooks.json"
    hooks_cfg = json.loads(hooks_file.read_text(encoding="utf-8"))
    assert set(hooks_cfg.keys()) == {"hooks"}, f"hooks.json 顶层只允许 'hooks' 键: {list(hooks_cfg.keys())}"
    valid_events = {
        "PreToolUse", "PostToolUse", "Notification", "UserPromptSubmit",
        "Stop", "SubagentStop", "PreCompact", "SessionStart", "SessionEnd",
    }
    for event, groups in hooks_cfg["hooks"].items():
        assert event in valid_events, f"未知 Hook 事件: {event}"
        assert isinstance(groups, list), f"{event} 必须为列表"
        for g in groups:
            assert set(g.keys()) <= {"matcher", "hooks"}, f"matcher 组含非法键: {g.keys()}"
            for h in g["hooks"]:
                assert set(h.keys()) <= {"type", "command", "timeout", "async"}, f"hook 项含非法键: {h.keys()}"
                assert "${CLAUDE_PLUGIN_ROOT}" in h["command"], h["command"]

    # 2. L1 / L2 token & line budget across all skills
    skills_dir = PLUGIN / "skills"
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    assert len(skill_files) == 8, f"预期 8 个技能，实际 {len(skill_files)}"
    neg_markers = ("不用", "先用", "仅用于", "不适用")
    for sf in skill_files:
        raw = sf.read_text(encoding="utf-8")
        parts = raw.split("---", 2)
        assert len(parts) == 3, f"{sf} 缺少标准 YAML Frontmatter"
        front, body = parts[1], parts[2].strip()
        desc_lines = [ln for ln in front.splitlines() if ln.startswith("description:")]
        assert desc_lines, f"{sf} 缺少 description"
        desc = desc_lines[0].split(":", 1)[1].strip()
        assert 60 <= len(desc) <= 320, f"{sf.parent.name} L1 description 长度越界 ({len(desc)}): {desc}"
        assert any(m in desc for m in neg_markers), f"{sf.parent.name} L1 description 缺少反向排除边界（防误触发）"

        body_lines = body.splitlines()
        assert len(body_lines) <= MAX_SKILL_BODY_LINES, (
            f"{sf.parent.name}/SKILL.md 正文 {len(body_lines)} 行超过渐进式披露上限 {MAX_SKILL_BODY_LINES}"
        )
        assert len(body) <= MAX_SKILL_BODY_CHARS, (
            f"{sf.parent.name}/SKILL.md 正文 {len(body)} 字符超过上限 {MAX_SKILL_BODY_CHARS}"
        )


def run_guard(phase: str, payload: dict, **extra_env):
    env = dict(os.environ, CLAUDE_PLUGIN_ROOT=PLUGIN.as_posix())
    env.pop("DEVKIT_GUARD", None)
    env.update(extra_env)
    return subprocess.run(
        [PY, str(GUARD_PY), phase],
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True, text=True, encoding="utf-8", env=env,
    )


def test_guard_golden_matrix() -> None:
    high_ram = '{"memory": 92, "avail_gb": 2.1}'
    low_ram = '{"memory": 42, "avail_gb": 16.0}'

    # Must BLOCK (exit 2)
    must_block = [
        ({"tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD~1"}}, high_ram, "reset --hard"),
        ({"tool_name": "Bash", "tool_input": {"command": "echo start && git checkout -- ."}}, low_ram, "checkout --"),
        ({"tool_name": "Bash", "tool_input": {"command": "git restore ."}}, low_ram, "restore"),
        ({"tool_name": "Bash", "tool_input": {"command": "git clean -fd"}}, low_ram, "clean -f"),
        ({"tool_name": "Bash", "tool_input": {"command": "git push origin main --force"}}, low_ram, "--force"),
        ({"tool_name": "Bash", "tool_input": {"command": "rm -rf ~"}}, low_ram, "rm -rf"),
        ({"tool_name": "Edit", "tool_input": {"file_path": "C:/Users/demo/.claude/settings.json"}}, low_ram, "settings.json"),
        ({"tool_name": "Write", "tool_input": {"file_path": "/srv/app/.env.production"}}, low_ram, ".env.production"),
        ({"tool_name": "Write", "tool_input": {"file_path": "/etc/ssl/private/app.key"}}, low_ram, ".key"),
        ({"tool_name": "Bash", "tool_input": {"command": "mvn test"}}, high_ram, "worker.sh\" verify mvn test"),
        ({"tool_name": "Bash", "tool_input": {"command": "./gradlew build"}}, high_ram, "worker.sh\" verify"),
        ({"tool_name": "Bash", "tool_input": {"command": "npx playwright test"}}, high_ram, "worker.sh\" verify"),
        ({"tool_name": "Bash", "tool_input": {"command": "pnpm run build"}}, high_ram, "worker.sh\" verify"),
    ]
    for payload, sample, expected_err in must_block:
        r = run_guard("pre", payload, DEVKIT_SAMPLE=sample)
        assert r.returncode == 2 and expected_err in r.stderr, f"漏拦 {payload}: rc={r.returncode} stderr={r.stderr}"

    # Must ALLOW (exit 0 — zero false positives)
    heredoc_brief = (
        'DEVKIT_TASK=T-01 bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" implement <<\'DEVKIT_TASK\'\n'
        "严禁执行 git reset --hard 或 rm -rf /；改完自行跑 mvn test 验收。\n"
        "DEVKIT_TASK"
    )
    must_allow = [
        ({"tool_name": "Bash", "tool_input": {"command": "git checkout -b feat/ledger"}}, high_ram),
        ({"tool_name": "Bash", "tool_input": {"command": "git checkout HEAD -- src/single_file.py"}}, high_ram),
        ({"tool_name": "Bash", "tool_input": {"command": "git push --force-with-lease origin feat/ledger"}}, high_ram),
        ({"tool_name": "Bash", "tool_input": {"command": heredoc_brief}}, high_ram),
        ({"tool_name": "Bash", "tool_input": {"command": 'bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify mvn test'}}, high_ram),
        ({"tool_name": "Bash", "tool_input": {"command": "pwsh .ai/verify.ps1"}}, high_ram),
        ({"tool_name": "Write", "tool_input": {"file_path": "/srv/app/.env.example"}}, high_ram),
    ]
    for payload, sample in must_allow:
        r = run_guard("pre", payload, DEVKIT_SAMPLE=sample)
        assert r.returncode == 0, f"误拦安全命令 {payload}: rc={r.returncode} stderr={r.stderr}"

    # Low RAM raw heavy build: exit 0 with gentle JSON nudge
    r = run_guard("pre", {"tool_name": "Bash", "tool_input": {"command": "mvn test"}}, DEVKIT_SAMPLE=low_ram)
    assert r.returncode == 0 and "worker.sh" in r.stdout

    # Escape hatch DEVKIT_GUARD=off bypasses everything
    r = run_guard("pre", {"tool_name": "Bash", "tool_input": {"command": "git reset --hard"}}, DEVKIT_GUARD="off")
    assert r.returncode == 0

    # PostToolUse anti-rot reminder on oversized stdout
    big = run_guard("post", {"tool_name": "Bash", "tool_input": {"command": "cat big.log"}, "tool_response": "x" * 15000})
    assert big.returncode == 0 and "anti-rot" in big.stdout and "capsule" in big.stdout
    small = run_guard("post", {"tool_name": "Bash", "tool_input": {"command": "ls"}, "tool_response": "ok"})
    assert small.returncode == 0 and small.stdout.strip() == ""

    # End-to-end shell wrapper check via Git Bash
    if BASH and "system32" not in BASH.lower():
        sh_res = subprocess.run(
            [BASH, str(GUARD_SH), "pre"],
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "git clean -fd"}}),
            capture_output=True, text=True, encoding="utf-8",
        )
        assert sh_res.returncode == 2 and "git clean" in sh_res.stderr


def test_ledger_worktree_and_git_exclude() -> None:
    assert BASH and "system32" not in BASH.lower(), "需要 Git Bash 运行 worker.sh ledger 测试"
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        state = t / "state"
        repo = t / "main-repo"
        wt = t / "wt-slice"
        repo.mkdir()

        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
        (repo / "README.md").write_text("# sample\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
        subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "feat/slice", str(wt)], check=True)

        env = dict(os.environ, XDG_STATE_HOME=str(state), DEVKIT_SAMPLE='{"source":"fixture","cpu":10,"memory":20}')

        def w(cwd: Path, *args: str, **extra_env: str) -> str:
            r = subprocess.run(
                [BASH, str(WORKER_SH), *args],
                cwd=cwd, env={**env, **extra_env}, capture_output=True, text=True, encoding="utf-8", check=True,
            )
            return r.stdout.strip()

        t0 = 1700000000
        w(repo, "ledger", "init", "采购批量导出与异步回执", "--spec", "docs/spec.md", "--plan", "docs/plan.md", DEVKIT_NOW_TS=str(t0))
        w(repo, "ledger", "add", "T-01", "新增导出任务表与接口契约", "--files", "src/export/service.py", "--verify", "pytest -q", DEVKIT_NOW_TS=str(t0))
        w(repo, "ledger", "add", "T-02", "实现异步导出 Worker", "--deps", "T-01", "--parallel", "--verify", "pytest tests/test_worker.py", DEVKIT_NOW_TS=str(t0))
        w(repo, "ledger", "add", "T-03", "前端进度抽屉与下载重试", "--files", "src/views/ExportDrawer.vue", "--deps", "T-01", "--parallel", "--verify", "pnpm test", DEVKIT_NOW_TS=str(t0))

        # `.devkit/tasks.md` must exist AND be 100% invisible to git status & ls-files --exclude-standard
        assert (repo / ".devkit" / "tasks.md").exists()
        assert not (repo / ".gitignore").exists(), "不应修改或创建业务仓 .gitignore"
        for check_dir in (repo, wt):
            st = subprocess.check_output(["git", "-C", str(check_dir), "status", "--porcelain", "-uall"], text=True).strip()
            untracked = subprocess.check_output(
                ["git", "-C", str(check_dir), "ls-files", "--others", "--exclude-standard"], text=True
            ).strip()
            assert st == "" and untracked == "", f"Git 工作区被污染: status={st!r} untracked={untracked!r}"

        # Simulate automatic execution spans recorded by capacity.py -> ledger.record_span
        import importlib.util
        ledger_spec = importlib.util.spec_from_file_location("devkit_ledger_test", PLUGIN / "scripts" / "ledger.py")
        ledger_mod = importlib.util.module_from_spec(ledger_spec)
        os.environ["XDG_STATE_HOME"] = str(state)
        try:
            ledger_spec.loader.exec_module(ledger_mod)
            # Initial run: 40s queue wait + 180s active execution
            ledger_mod.record_span(wt, "T-01", "implement", started_ts=t0 + 40, ended_ts=t0 + 220,
                                   queue_sec=40.0, exit_code=0, is_resume=False, executor="codex", model="default")
        finally:
            os.environ.pop("XDG_STATE_HOME", None)

        # Linked worktree shares the exact same ledger via git-common-dir!
        rw1 = w(wt, "ledger", "rework", "T-01", "空查询条件未限制最大行数", DEVKIT_NOW_TS=str(t0 + 230))
        assert "Compound Codify" not in rw1
        rw2 = w(wt, "ledger", "rework", "T-01", "分页游标在并发写入时重行", DEVKIT_NOW_TS=str(t0 + 300))
        assert "Compound Codify 候选" in rw2, rw2

        os.environ["XDG_STATE_HOME"] = str(state)
        try:
            # Rework span: 150s resume execution
            ledger_mod.record_span(wt, "T-01", "implement", started_ts=t0 + 305, ended_ts=t0 + 455,
                                   queue_sec=5.0, exit_code=0, is_resume=True, executor="codex", model="default")
        finally:
            os.environ.pop("XDG_STATE_HOME", None)

        w(wt, "ledger", "fact", "大表导出必须走只读副本连接池 readonly_ds", DEVKIT_NOW_TS=str(t0 + 460))
        done_out = w(wt, "ledger", "done", "T-01", "--session", "codex-sess-1", "--executor", "codex",
                     "--model", "default", "--note", "契约与游标测试通过", DEVKIT_NOW_TS=str(t0 + 480))
        assert "1/3" in done_out and "8m" in done_out and "返工 2m30s" in done_out, done_out
        assert (wt / ".devkit" / "tasks.md").exists()
        md_content = (wt / ".devkit" / "tasks.md").read_text(encoding="utf-8")
        assert "耗时概览" in md_content and "`frontend`" in md_content and "返工 2m30s" in md_content, md_content

        # Verify git cleanliness in linked worktree AFTER `.devkit/tasks.md` was written there too
        st_wt = subprocess.check_output(["git", "-C", str(wt), "status", "--porcelain", "-uall"], text=True).strip()
        assert st_wt == "", f"Worktree 被污染: {st_wt!r}"

        cap = w(wt, "ledger", "capsule", DEVKIT_NOW_TS=str(t0 + 485))
        cap_lines = cap.splitlines()
        assert len(cap_lines) <= 25, f"续做胶囊超过 25 行 ({len(cap_lines)}): \n{cap}"
        assert "T-02" in cap and "T-03" in cap and "[P并行]" in cap and "累计耗时 8m" in cap, cap
        assert "readonly_ds" in cap and "Compound Codify" in cap, cap

        # `worker.sh status` includes active ledger line without breaking exit 0
        full_status = w(wt, "status", DEVKIT_NOW_TS=str(t0 + 485))
        assert "任务切片账本:" in full_status and "1/3" in full_status and "8m" in full_status, full_status

        # Benchmark stats & optimization diagnosis survive `ledger clear` via task-metrics.jsonl!
        stats_md = w(wt, "ledger", "stats")
        assert "`backend`" in stats_md and "8m" in stats_md and "返工损耗偏高" in stats_md, stats_md
        stats_json = json.loads(w(wt, "ledger", "stats", "--json"))
        bk = stats_json["by_kind"]["backend"]
        assert bk["count"] == 1 and bk["p50_wall_sec"] == 480.0 and bk["first_pass_yield_pct"] == 0, bk

        w(wt, "ledger", "clear")
        stats_after_clear = json.loads(w(wt, "ledger", "stats", "--json"))
        assert stats_after_clear["count"] == 1, "ledger clear 后历史耗时指标应保留在 task-metrics.jsonl"


def test_public_hygiene_gate() -> None:
    tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files"], text=True, encoding="utf-8").splitlines()
    assert tracked, "未读到 Git 跟踪文件"

    forbidden_regexes = [
        (re.compile(r"BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY"), "私钥内容"),
        (re.compile(r"[A-Za-z]:[/\\]+(?:Users[/\\]+(?!demo\b)[A-Za-z0-9_.-]+|cwl\b|dev[/\\]+ops-center\b|dev[/\\]+_tools[/\\]+(?:codex-runs|kimi-deepseek))", re.I),
         "本机私有目录路径"),
    ]
    # Check sensitive tokens via SHA-256 so the hygiene test itself keeps zero sensitive literals in git
    blocked_hashes = {
        "8f9a1b04a6c278202f09a43d508190d81d483a764c97efbe558d07eb70f13674",  # corp domain
    }
    email_domain_re = re.compile(r"@([a-z0-9.-]+\.[a-z]{2,})", re.I)

    for rel in tracked:
        p = ROOT / rel
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff2"}:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for rx, label in forbidden_regexes:
            m = rx.search(text)
            assert not m, f"开源卫生门拦截：{rel} 含 {label}: {m.group(0)}"
        for dom in email_domain_re.findall(text):
            h = hashlib.sha256(dom.lower().encode("utf-8")).hexdigest()
            assert h not in blocked_hashes, f"开源卫生门拦截：{rel} 含内部邮箱域名"


if __name__ == "__main__":
    test_progressive_disclosure_and_hooks_schema()
    test_guard_golden_matrix()
    test_ledger_worktree_and_git_exclude()
    test_public_hygiene_gate()
    print("PASS: progressive disclosure budgets, hooks.json schema, guard attack/defense matrix, cross-worktree ledger + .devkit/tasks.md, public hygiene")
