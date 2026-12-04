"""Shared admission across concurrent processes (native Windows + Git Bash). Run: python tests/capacity_test.py"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

scripts = Path(__file__).resolve().parents[1] / "plugins/devkit/scripts"
sys.path.insert(0, str(scripts))
import worker as _devkit_worker
spec = importlib.util.spec_from_file_location("capacity", scripts / "capacity.py")
capacity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capacity)
BASH = os.environ.get("DEVKIT_BASH") or _devkit_worker.find_git_bash() or shutil.which("bash")
PY = sys.executable
WORKER = [BASH, str(scripts / "worker.sh")]


def py(code):
    return [PY, "-c", code]


class CapacityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / "state/agent-devkit"
        self.state.mkdir(parents=True)
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.state.parent))
        self.env.pop("DEVKIT_ACTIVE_JOB", None)
        self.env.update(DEVKIT_MAX_SLOTS="1", DEVKIT_RAMP_SECONDS="0",
                        DEVKIT_SAMPLE='{"source": "fixture", "cpu": 10, "memory": 20}')
        self.seed(cpu=10, memory=20)

    def seed(self, **values):
        (self.state / "pressure.json").write_text(json.dumps(
            dict(values, source="fixture", time=time.time())))

    def status(self, cwd=None):
        return subprocess.check_output(WORKER + ["status"], env=self.env, cwd=cwd,
                                       encoding="utf-8")

    def wait_for(self, path, tries=400):
        for _ in range(tries):
            if path.exists():
                return True
            time.sleep(0.05)
        return False

    def test_sessions_share_slot_and_preserve_exit_code(self):
        first_dir, second_dir = self.root / "A", self.root / "B"
        first_dir.mkdir()
        second_dir.mkdir()
        hold = ("from pathlib import Path; import time; Path('started').touch()\n"
                "while not Path('finish').exists(): time.sleep(0.1)")
        first = subprocess.Popen(WORKER + ["verify", *py(hold)], cwd=first_dir, env=self.env)
        try:
            self.assertTrue(self.wait_for(first_dir / "started"))
            self.assertIn(str(first_dir), self.status())
            second = subprocess.Popen(
                WORKER + ["verify", *py("from pathlib import Path; Path('started').touch(); raise SystemExit(19)")],
                cwd=second_dir, env=self.env, stderr=subprocess.PIPE, encoding="utf-8")
            try:
                self.assertIn("等待", second.stderr.readline())
                snapshot = self.status()
                self.assertIn(str(first_dir), snapshot)
                self.assertIn("等待 ·", snapshot)
                self.assertIn(str(second_dir), snapshot)
                self.assertIn("运行", snapshot)
                self.assertFalse((second_dir / "started").exists())
                (first_dir / "finish").touch()
                self.assertEqual(first.wait(10), 0)
                self.assertEqual(second.wait(15), 19)
                self.assertTrue((second_dir / "started").exists())
            finally:
                second.stderr.close()
                if second.poll() is None:
                    second.kill()
                    second.wait(10)
        finally:
            (first_dir / "finish").touch()
            first.wait(10)

    def test_pressure_blocks_then_recovers(self):
        env = {k: v for k, v in self.env.items() if k != "DEVKIT_SAMPLE"}
        with patch.dict(os.environ, env, clear=True), patch.object(capacity, "WAIT_SECONDS", 0):
            for cpu, memory in ((100, 83), (50, 85)):
                self.seed(cpu=cpu, memory=memory)
                self.assertEqual(capacity.run("verify", py(f"open(r'{self.root / 'ran'}','w')")), 75)
                self.assertFalse((self.root / "ran").exists())
            self.seed(cpu=20, memory=84)
            self.assertEqual(capacity.run("verify", py("pass")), 0)

    def test_released_slot_refreshes_old_high_sample_once(self):
        self.seed(cpu=99, memory=40)
        released = time.time()
        with patch.object(capacity, "sample", return_value={"source": "fixture", "cpu": 95, "memory": 83}) as probe:
            self.assertEqual(capacity.recent(self.state, released)["cpu"], 95)
            self.assertEqual(capacity.recent(self.state, released)["cpu"], 95)
            probe.assert_called_once()

    def test_budget_defaults_and_user_overrides(self):
        cases = (("jest file", "jest file --runInBand"), ("jest -w3", "jest -w3"),
                 ("npx vitest run x", "npx vitest run x --maxWorkers=1"),
                 ("npx.cmd vitest run x", "npx.cmd vitest run x --maxWorkers=1"),
                 ("vitest", "vitest run --maxWorkers=1"),
                 ("pnpm exec playwright test", "pnpm exec playwright test --workers=1"),
                 ("jest -- a", "jest --runInBand -- a"),
                 ("vitest run --maxWorkers 2", "vitest run --maxWorkers 2"),
                 ("npm test -- a", "npm test -- a"))
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(capacity.bounded_command(source.split()), expected.split())

    def test_nested_verify_reuses_outer_slot_and_saves_result(self):
        # The outer process is a fake Codex implementation invoking the real verify entry point.
        result = subprocess.run([PY, str(scripts / "capacity.py"), "implement",
                                 *WORKER, "verify", *py("raise SystemExit(17)")], env=self.env,
                                cwd=self.root, timeout=30)
        self.assertEqual(result.returncode, 17)
        output = self.status(self.root)
        self.assertIn("退出码 17", output)
        self.assertIn("执行名额 0/1", output)

    def test_remote_nested_verify_queues_behind_local_build_slot(self):
        # A remote implement worker running verify must NOT bypass a busy local build slot.
        a, b = self.root / "local_busy", self.root / "remote_nested"
        busy = self.hold(a, self.env)
        try:
            self.assertTrue(self.wait_for(a / "started"))
            b.mkdir()
            quick = dict(self.env, DEVKIT_WAIT_SECONDS="2")
            res = subprocess.run(
                [PY, str(scripts / "capacity.py"), "implement", *WORKER, "verify", *py("open('ran','w')")],
                cwd=b, env=quick, capture_output=True, encoding="utf-8", timeout=30,
            )
            self.assertEqual(res.returncode, 75, res.stderr)
            self.assertIn("名额已满", res.stderr)
            self.assertFalse((b / "ran").exists())
        finally:
            (a / "finish").touch()
            busy.wait(15)
            busy.stderr.close()

    def hold(self, folder, env):
        folder.mkdir()
        code = ("from pathlib import Path; import time; Path('started').touch()\n"
                "while not Path('finish').exists(): time.sleep(0.1)")
        return subprocess.Popen(WORKER + ["verify", *py(code)], cwd=folder, env=env,
                                stderr=subprocess.PIPE, encoding="utf-8")

    def test_spare_capacity_runs_jobs_in_parallel(self):
        env = dict(self.env, DEVKIT_MAX_SLOTS="2")
        a, b = self.root / "A", self.root / "B"
        first, second = self.hold(a, env), self.hold(b, env)
        try:
            self.assertTrue(self.wait_for(a / "started") and self.wait_for(b / "started"))
            self.assertIn("执行名额 2/2", subprocess.check_output(
                WORKER + ["status"], env=env, encoding="utf-8"))
        finally:
            for folder, proc in ((a, first), (b, second)):
                (folder / "finish").touch()
                proc.wait(15)
                proc.stderr.close()

    def test_extra_job_waits_for_ramp_and_headroom(self):
        env = dict(self.env, DEVKIT_MAX_SLOTS="3", DEVKIT_RAMP_SECONDS="600")
        a, b = self.root / "A", self.root / "B"
        first = self.hold(a, env)
        try:
            self.assertTrue(self.wait_for(a / "started"))
            b.mkdir()
            second = subprocess.run(WORKER + ["verify", *py("open('ran','w')")], cwd=b,
                                    env=dict(env, DEVKIT_WAIT_SECONDS="2"), capture_output=True,
                                    encoding="utf-8", timeout=60)
            self.assertEqual(second.returncode, 75)
            self.assertIn("刚启动", second.stderr)
            self.assertFalse((b / "ran").exists())
        finally:
            (a / "finish").touch()
            first.wait(15)
            first.stderr.close()
        self.assertTrue(capacity.pressure({"cpu": 76, "memory": 10}, running=1))
        self.assertFalse(capacity.pressure({"cpu": 76, "memory": 10}, running=0))

    def test_learned_ceiling_drops_on_overload_and_recovers(self):
        jobs = [{}, {}]
        with patch.dict(os.environ, {"DEVKIT_RAMP_SECONDS": "0"}):
            self.seed(cpu=95, memory=50)
            note, _ = capacity.admission_note(self.state, 4, jobs, learn=True)
            self.assertIn("负载", note)
            state = json.loads((self.state / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(capacity.effective_cap(state, 4), 2)
            self.assertIn("名额已满 2/2", capacity.admission_note(self.state, 4, jobs, learn=True)[0])
            self.seed(cpu=20, memory=30)
            self.assertIsNone(capacity.admission_note(self.state, 4, [{}], learn=True)[0])
            state = json.loads((self.state / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(capacity.effective_cap(state, 4), 3)

    def test_full_verify_has_own_lane(self):
        # One normal slot is busy: a full verification still starts in its own lane, a second full
        # one queues behind it, and a normal job still queues for the normal slot.
        a, b, c, d = (self.root / n for n in "ABCD")
        normal = self.hold(a, self.env)
        b.mkdir()
        code = ("from pathlib import Path; import time; Path('started').touch()\n"
                "while not Path('finish').exists(): time.sleep(0.1)")
        full = subprocess.Popen(WORKER + ["verify", *py(code), "-Full"], cwd=b, env=self.env,
                                stderr=subprocess.PIPE, encoding="utf-8")
        try:
            self.assertTrue(self.wait_for(a / "started") and self.wait_for(b / "started"))
            snapshot = self.status()
            self.assertIn("执行名额 1/1", snapshot)
            self.assertIn("全量验证通道 1/1", snapshot)
            self.assertIn("运行·全量 ·", snapshot)
            quick = dict(self.env, DEVKIT_WAIT_SECONDS="2")
            for folder, extra, note in ((c, ["-Full"], "全量验证通道已占用"), (d, [], "名额已满")):
                folder.mkdir()
                result = subprocess.run(WORKER + ["verify", *py("open('ran','w')"), *extra], cwd=folder,
                                        env=quick, capture_output=True, encoding="utf-8", timeout=60)
                self.assertEqual(result.returncode, 75)
                self.assertIn(note, result.stderr)
                self.assertFalse((folder / "ran").exists())
        finally:
            for folder, proc in ((a, normal), (b, full)):
                (folder / "finish").touch()
                proc.wait(15)
                proc.stderr.close()

    def test_lane_classification(self):
        lane = capacity.lane
        self.assertEqual(lane("verify", ["pwsh", "-File", ".ai/verify.ps1", "be", "-Repo", "x"]), "full")
        self.assertEqual(lane("verify", ["pwsh", "-File", ".ai/verify.ps1", "fe", "-Fast"]), "normal")
        self.assertEqual(lane("verify", ["bash", "-c", "pwsh -File .ai/verify.ps1 changed -Full"]), "full")
        self.assertEqual(lane("verify", ["pwsh", "-File", ".ai/verify.ps1", "changed", "-PlanOnly"]), "normal")
        self.assertEqual(lane("verify", ["mvn", "test"]), "normal")
        self.assertEqual(lane("implement", ["codex", "-Full"]), "remote")
        self.assertEqual(lane("evidence", ["agy"]), "remote")
        for level in ("full", "normal"):
            with patch.object(capacity, "_plan_level", return_value=level):
                self.assertEqual(lane("verify", ["pwsh", "-File", ".ai/verify.ps1", "changed"]), level)
                self.assertEqual(lane("verify", ["bash", "-c", "cd X && pwsh -File .ai/verify.ps1 changed"]), level)
        self.assertEqual(capacity._verify_tokens(
            ["bash", "-lc", 'cd /d/x && pwsh -NoProfile -File .ai/verify.ps1 changed -Path "D:\\a b" 2>&1 | tail']),
            [".ai/verify.ps1", "changed", "-Path", "D:/a b"])

    def test_full_lane_load_does_not_lower_normal_ceiling(self):
        with patch.dict(os.environ, {"DEVKIT_RAMP_SECONDS": "0"}):
            self.seed(cpu=95, memory=50)
            note, _ = capacity.admission_note(self.state, 4, [{}], learn=True, others=[{}])
            self.assertIn("负载", note)
            self.assertEqual(capacity.effective_cap(capacity.read_json(self.state / "state.json"), 4), 4)
            # Same overload without a full job running does lower it.
            capacity.admission_note(self.state, 4, [{}], learn=True)
            self.assertEqual(capacity.effective_cap(capacity.read_json(self.state / "state.json"), 4), 1)

    def test_ceiling_follows_hardware(self):
        with patch.dict(os.environ, {"DEVKIT_MAX_SLOTS": ""}):
            cap = capacity.ceiling()
        self.assertGreaterEqual(cap, 1)
        self.assertLessEqual(cap, max(1, (os.cpu_count() or 1) // capacity.CPUS_PER_SLOT))

    def test_stray_nested_verify_is_refused(self):
        env = dict(self.env, DEVKIT_ACTIVE_JOB="not-running")
        result = subprocess.run(WORKER + ["verify", *py("pass")], env=env, cwd=self.root,
                                capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 75)

    def test_finished_job_kills_leftover_grandchild_and_releases_slot(self):
        grandchild = "import time; from pathlib import Path; Path('ready').touch(); time.sleep(4); Path('leaked').touch()"
        spawn = ("import subprocess,sys,time; from pathlib import Path\n"
                 "subprocess.Popen([sys.executable,'-c',sys.argv[1]])\n"
                 "while not Path('ready').exists(): time.sleep(0.05)")
        result = subprocess.run(WORKER + ["verify", PY, "-c", spawn, grandchild], env=self.env,
                                cwd=self.root, timeout=30)
        self.assertEqual(result.returncode, 0)
        self.assertIn("执行名额 0/1", self.status(self.root))
        time.sleep(4.5)
        self.assertFalse((self.root / "leaked").exists())

    def test_clean_revision_and_failed_proof(self):
        project = self.root / "repo"
        project.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=test@example.org",
                        "commit", "-q", "--allow-empty", "-m", "fixture"], cwd=project, check=True)
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True).strip()
        subprocess.run(WORKER + ["verify", *py("pass")], env=self.env, cwd=project, check=True)
        self.assertIn(sha + " → " + sha, self.status(project))
        (project / "new.txt").touch()
        subprocess.run(WORKER + ["verify", *py("raise SystemExit(1)")], env=self.env, cwd=project)
        result = self.status(project)
        self.assertIn("退出码 1", result)
        self.assertIn("含未提交改动", result)

    def test_unavailable_probe_is_explicit(self):
        with patch.object(capacity, "_system_times", side_effect=OSError):
            result = capacity.sample()
        self.assertEqual(result, {"source": "Windows"})
        self.assertIn("不可用", capacity.summary(result))

    def test_real_host_measurement(self):
        data = capacity.sample()
        self.assertTrue(0 <= data["cpu"] <= 100 and 0 <= data["memory"] <= 100, data)
        self.assertIn("avail_gb", data)
        self.assertGreaterEqual(data["avail_gb"], 0)

    def test_remote_lane_runs_even_when_local_build_slot_full_and_memory_high(self):
        a, b = self.root / "A", self.root / "B"
        busy_build = self.hold(a, self.env)
        try:
            self.assertTrue(self.wait_for(a / "started"))
            b.mkdir()
            high_mem_env = dict(self.env, DEVKIT_SAMPLE='{"source": "fixture", "cpu": 40, "memory": 88, "avail_gb": 1.2}')
            self.seed(cpu=40, memory=88, avail_gb=1.2)
            # Remote implement/evidence is IO-bound: must NOT be blocked by local build slot or 88% RAM.
            res = subprocess.run([PY, str(scripts / "capacity.py"), "implement", *py("open('ran','w')")],
                                 cwd=b, env=high_mem_env, capture_output=True, encoding="utf-8", timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue((b / "ran").exists())
        finally:
            (a / "finish").touch()
            busy_build.wait(15)
            busy_build.stderr.close()

    def test_extra_coding_dispatch_waits_for_free_ram(self):
        # 写代码派工交回后还要在本机编译、跑自检：已有一个在跑时，可用内存不够就不再开新的
        writer, reader = {"command": "agent-worker"}, {"command": "只读调查"}
        self.seed(cpu=30, memory=90, avail_gb=2.0)
        note, _ = capacity.admission_note(self.state, 4, [writer], remote=True, implement=True)
        self.assertIn("可用内存 2.0 GB", note or "")
        self.assertIsNone(capacity.admission_note(self.state, 4, [], remote=True, implement=True)[0], "第一个照开")
        self.assertIsNone(capacity.admission_note(self.state, 4, [reader], remote=True, implement=True)[0], "只读调查不算")
        self.assertIsNone(capacity.admission_note(self.state, 4, [writer], remote=True)[0], "只读调查本身不受限")
        self.seed(cpu=30, memory=60, avail_gb=6.0)
        self.assertIsNone(capacity.admission_note(self.state, 4, [writer], remote=True, implement=True)[0])
        note, _ = capacity.admission_note(self.state, 2, [writer, writer], remote=True, implement=True)
        self.assertIn("写代码任务已占用 2/2", note or "")

    def test_avail_gb_prevents_pagefile_thrashing(self):
        low_avail = {"source": "fixture", "cpu": 20, "memory": 70, "avail_gb": 1.0}
        self.assertTrue(capacity.pressure(low_avail, running=0, lane_kind="normal"))
        self.assertTrue(capacity.pressure(low_avail, running=0, lane_kind="full"))
        self.assertFalse(capacity.pressure(low_avail, running=0, lane_kind="remote"))
        ok_avail = {"source": "fixture", "cpu": 20, "memory": 70, "avail_gb": 4.0}
        self.assertFalse(capacity.pressure(ok_avail, running=0, lane_kind="normal"))
        self.assertFalse(capacity.pressure(ok_avail, running=0, lane_kind="full"))

    def test_elastic_jobs_and_priority(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DEVKIT_BUILD_JOBS", None)
            os.environ.pop("DEVKIT_PRIORITY", None)
            solo = capacity.elastic_jobs(running_local=0)
            self.assertGreaterEqual(solo, 2)
            self.assertLessEqual(capacity.elastic_jobs(running_local=1), solo)
            self.assertEqual(capacity.elastic_jobs(running_local=2), 1)
            self.assertEqual(capacity.priority_flag("normal"), capacity.BELOW_NORMAL_PRIORITY_CLASS)
            self.assertEqual(capacity.priority_flag("full"), capacity.BELOW_NORMAL_PRIORITY_CLASS)
            self.assertEqual(capacity.priority_flag("remote"), 0)

    def test_node_memory_cap_preserves_explicit_override(self):
        env_default = dict(self.env)
        env_default.pop("NODE_OPTIONS", None)
        out = subprocess.check_output(
            WORKER + ["verify", *py("import os; print(os.environ.get('NODE_OPTIONS', ''))")],
            env=env_default, cwd=self.root, encoding="utf-8", timeout=30)
        self.assertIn("--max-old-space-size=3072", out)
        env_custom = dict(self.env, NODE_OPTIONS="--max-old-space-size=6144")
        out2 = subprocess.check_output(
            WORKER + ["verify", *py("import os; print(os.environ.get('NODE_OPTIONS', ''))")],
            env=env_custom, cwd=self.root, encoding="utf-8", timeout=30)
        self.assertIn("--max-old-space-size=6144", out2)
        self.assertNotIn("3072", out2)

    def test_shared_cache_across_linked_worktrees(self):
        main_repo = self.root / "main-repo"
        main_repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=main_repo, check=True)
        subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=test@example.org",
                        "commit", "-q", "--allow-empty", "-m", "init"], cwd=main_repo, check=True)
        wt = self.root / "wt-feat"
        subprocess.run(["git", "worktree", "add", "-q", "-b", "feat", str(wt)], cwd=main_repo, check=True)
        cache_home = self.root / "xdg-cache"
        env_main = {"XDG_CACHE_HOME": str(cache_home)}
        env_wt = {"XDG_CACHE_HOME": str(cache_home)}
        c1 = capacity.shared_cache_env(env_main, cwd=main_repo)
        c2 = capacity.shared_cache_env(env_wt, cwd=wt)
        self.assertIsNotNone(c1)
        self.assertEqual(c1, c2)
        self.assertEqual(env_main["CARGO_TARGET_DIR"], env_wt["CARGO_TARGET_DIR"])
        self.assertEqual(env_main["GOCACHE"], env_wt["GOCACHE"])
        # Respect explicit user override and opt-out
        env_override = {"XDG_CACHE_HOME": str(cache_home), "CARGO_TARGET_DIR": "custom-dir"}
        capacity.shared_cache_env(env_override, cwd=wt)
        self.assertEqual(env_override["CARGO_TARGET_DIR"], "custom-dir")
        env_off = {"XDG_CACHE_HOME": str(cache_home), "DEVKIT_SHARED_CACHE": "0"}
        self.assertIsNone(capacity.shared_cache_env(env_off, cwd=wt))
        self.assertNotIn("CARGO_TARGET_DIR", env_off)

    def test_jvm_memory_caps_and_gradle_no_daemon(self):
        env = {}
        capacity.apply_memory_caps(env, full=False)
        self.assertIn("-Xmx2048m", env["MAVEN_OPTS"])
        self.assertIn("-Xmx2048m", env["GRADLE_OPTS"])
        self.assertIn("-Dorg.gradle.daemon=false", env["GRADLE_OPTS"])
        env_user = {"GRADLE_OPTS": "-Xmx4096m -Dorg.gradle.daemon=true"}
        capacity.apply_memory_caps(env_user, full=False)
        self.assertEqual(env_user["GRADLE_OPTS"], "-Xmx4096m -Dorg.gradle.daemon=true")

    def test_clean_dry_run_and_apply(self):
        stale = self.state / "wait-dead.json"
        stale.write_text(json.dumps({"owner": 999999, "queued": 1}), encoding="utf-8")
        dry = subprocess.check_output(WORKER + ["clean"], env=self.env, cwd=self.root, encoding="utf-8", timeout=30)
        self.assertIn("可清理过期状态/缓存文件", dry)
        self.assertTrue(stale.exists())
        applied = subprocess.check_output(WORKER + ["clean", "--apply"], env=self.env, cwd=self.root, encoding="utf-8", timeout=30)
        self.assertIn("已清理过期状态/缓存文件", applied)
        self.assertFalse(stale.exists())

    def test_learned_cap_decays_after_idle_period(self):
        old_state = {"learned_cap": 1, "learned_at": time.time() - capacity.LEARNED_CAP_DECAY_SECONDS - 10}
        self.assertEqual(capacity.effective_cap(old_state, 4), 4)
        fresh_state = {"learned_cap": 1, "learned_at": time.time()}
        self.assertEqual(capacity.effective_cap(fresh_state, 4), 1)

    def test_ledger_init_resets_on_new_goal_and_rolls_up_parent_workspace(self):
        ledger_spec = importlib.util.spec_from_file_location("devkit_ledger_test", scripts / "ledger.py")
        ledger_mod = importlib.util.module_from_spec(ledger_spec)
        ledger_spec.loader.exec_module(ledger_mod)
        ws = self.root / "multi-ws"
        sub = ws / "sub-repo"
        ws.mkdir()
        sub.mkdir()
        subprocess.run(["git", "init", "-q", str(sub)], check=True)
        env = dict(self.env, DEVKIT_STATE_DIR=str(self.state))
        subprocess.run([PY, str(scripts / "ledger.py"), "init", "Goal A"], cwd=ws, env=env, check=True, capture_output=True)
        subprocess.run([PY, str(scripts / "ledger.py"), "add", "T-01", "Old task"], cwd=ws, env=env, check=True, capture_output=True)
        subprocess.run([PY, str(scripts / "ledger.py"), "start", "T-01"], cwd=ws, env=env, check=True, capture_output=True)
        # Re-init with a different goal must reset old tasks rather than inherit stale started_ts
        subprocess.run([PY, str(scripts / "ledger.py"), "init", "Goal B"], cwd=ws, env=env, check=True, capture_output=True)
        subprocess.run([PY, str(scripts / "ledger.py"), "add", "T-01", "New task"], cwd=ws, env=env, check=True, capture_output=True)
        # Record span from child repo -> should roll up to parent workspace ledger because T-01 lives there
        with patch.dict(os.environ, env, clear=False):
            t_now = time.time()
            ledger_mod.record_span(sub, "T-01", "implement", t_now - 12.0, t_now, queue_sec=0.5, exit_code=0)
        ws_json = self.state / "ledgers" / f"{ledger_mod.repo_key(ws.resolve())}.json"
        data = json.loads(ws_json.read_text(encoding="utf-8"))
        self.assertEqual(data["goal"], "Goal B")
        self.assertEqual(len(data["tasks"]), 1)
        self.assertEqual(data["tasks"][0]["title"], "New task")
        self.assertGreaterEqual(data["tasks"][0]["exec_sec"], 11.0)

    def priority_project(self):
        project = self.root / "proj"
        (project / ".worktrees/p9-prepay-proto/web").mkdir(parents=True)
        (project / ".worktrees/sample-ui/web").mkdir(parents=True)
        (project / ".devkit-priority").write_text(
            "# 注释行\n财务 = prepay|payment|817960\n", encoding="utf-8")
        return project

    def test_priority_matches_directory_branch_task_and_override(self):
        project = self.priority_project()
        fin = project / ".worktrees/p9-prepay-proto/web"
        other = project / ".worktrees/sample-ui/web"
        self.assertEqual(capacity.job_priority({}, fin), (1, "财务"))
        self.assertEqual(capacity.job_priority({}, other), (0, ""))
        self.assertEqual(capacity.job_priority({"DEVKIT_TASK": "817960-p7"}, other), (1, "财务"))
        gitdir = self.root / "gitdir"
        gitdir.mkdir()
        (gitdir / "HEAD").write_text("ref: refs/heads/feat/payment-fix\n", encoding="utf-8")
        (other / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
        self.assertEqual(capacity.job_priority({}, other), (1, "财务"))
        self.assertEqual(capacity.job_priority({"DEVKIT_QUEUE_PRIORITY": "normal"}, fin), (0, ""))
        self.assertEqual(capacity.job_priority({"DEVKIT_QUEUE_PRIORITY": "high"}, self.root), (1, "指定"))

    def test_normal_job_yields_only_to_higher_priority_in_same_group(self):
        ahead = {"id": "fin", "owner": os.getpid(), "queued": time.time(), "lane": "remote",
                 "priority": 1, "priority_label": "财务"}
        (self.state / "wait-fin.json").write_text(json.dumps(ahead), encoding="utf-8")
        note = capacity.yield_note(self.state, {"id": "me", "lane": "remote", "priority": 0})
        self.assertIn("让行：财务任务优先", note)
        self.assertIsNone(capacity.yield_note(self.state, {"id": "me", "lane": "normal", "priority": 0}))
        self.assertIsNone(capacity.yield_note(self.state, {"id": "me2", "lane": "remote", "priority": 1}))

    def test_waiting_priority_job_starts_before_earlier_normal_job(self):
        project = self.priority_project()
        holder = project / "holder"
        holder.mkdir()
        normal = project / ".worktrees/sample-ui/web"
        fin = project / ".worktrees/p9-prepay-proto/web"
        hold = ("from pathlib import Path; import time; Path('started').touch()\n"
                "while not Path('finish').exists(): time.sleep(0.1)")
        first = subprocess.Popen(WORKER + ["verify", *py(hold)], cwd=holder, env=self.env)
        procs = [first]
        try:
            self.assertTrue(self.wait_for(holder / "started"))
            second = subprocess.Popen(WORKER + ["verify", *py(hold)], cwd=normal, env=self.env,
                                      stderr=subprocess.PIPE, encoding="utf-8")
            procs.append(second)
            self.assertIn("等待", second.stderr.readline())
            third = subprocess.Popen(WORKER + ["verify", *py(hold)], cwd=fin, env=self.env,
                                     stderr=subprocess.PIPE, encoding="utf-8")
            procs.append(third)
            self.assertIn("等待", third.stderr.readline())
            self.assertIn("优先（财务）", self.status())
            (holder / "finish").touch()
            self.assertEqual(first.wait(10), 0)
            self.assertTrue(self.wait_for(fin / "started"))
            self.assertFalse((normal / "started").exists())
            (fin / "finish").touch()
            self.assertEqual(third.wait(10), 0)
            self.assertTrue(self.wait_for(normal / "started"))
            (normal / "finish").touch()
            self.assertEqual(second.wait(10), 0)
        finally:
            for folder in (holder, normal, fin):
                (folder / "finish").touch()
            for proc in procs:
                if proc.poll() is None:
                    proc.kill()
                proc.wait(10)
                if proc.stderr:
                    proc.stderr.close()


if __name__ == "__main__":
    unittest.main()
