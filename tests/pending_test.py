"""Exercise the installed ledger interface with separate processes, never the user's ledger."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKER = Path(os.environ.get("DEVKIT_TEST_WORKER", ROOT / "plugins/devkit/scripts/worker.py"))


class PendingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "sample repo"
        self.env = dict(os.environ, DEVKIT_STATE_DIR=str(self.root / "state"), DEVKIT_LEDGER_ROOT="")
        subprocess.run(["git", "init", "-q", self.repo], check=True)

    def ledger(self, *args, cwd=None, code=0):
        p = subprocess.run([sys.executable, str(WORKER), "ledger", *args], cwd=cwd or self.repo,
                           env=self.env, capture_output=True, encoding="utf8", timeout=30)
        self.assertEqual(code, p.returncode, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def record(self, cwd=None):
        self.ledger("pending", "add", "export", "history", "历史数据能否导出",
                    "--impact", "影响旧版记录", "--source", "spec.md#3", cwd=cwd)

    def test_resume_after_reset_and_clear(self):
        self.record()
        self.assertIn("export/history", self.ledger("status", "--quiet-empty"))
        self.ledger("init", "first")
        self.ledger("init", "second", "--reset")
        self.ledger("add", "T1", "unrelated")
        self.ledger("done", "T1")
        capsule = self.ledger("capsule")
        self.assertIn("export/history", capsule)
        self.assertLessEqual(len(capsule.splitlines()), 25)
        self.ledger("clear")
        self.assertIn("export/history", self.ledger("capsule"))
        self.ledger("pending", "check", "billing")
        self.assertIn("影响旧版记录", self.ledger("pending", "check", "export", code=1))
        self.ledger("pending", "resolve", "export", "history", "允许", code=2)
        self.ledger("pending", "resolve", "export", "history", "按有效权限导出", "--source", "policy.md#9")
        self.ledger("pending", "check", "export")
        self.assertNotIn("export/history", self.ledger("capsule"))
        history = self.ledger("pending", "list", "--all")
        for evidence in ("历史数据能否导出", "spec.md#3", "按有效权限导出", "policy.md#9"):
            self.assertIn(evidence, history)

    def test_scope_and_worktree(self):
        self.record()
        subprocess.run(["git", "-C", self.repo, "-c", "user.email=test@example.org",
                        "-c", "user.name=test", "commit", "-qm", "base", "--allow-empty"], check=True)
        wt = self.root / "other checkout"
        subprocess.run(["git", "-C", self.repo, "worktree", "add", "-q", "--detach", wt], check=True)
        self.assertIn("export/history", self.ledger("pending", cwd=wt))
        self.assertNotIn("export/history", self.ledger("pending", cwd=self.root))
        self.ledger("pending", "add", "export", "history", "覆盖", "--impact", "变更", "--source", "a", code=2)
        self.assertIn("历史数据能否导出", self.ledger("pending"))
        self.assertEqual(b"", subprocess.check_output(["git", "-C", self.repo, "status", "--porcelain"]))

    def test_corrupt_state_does_not_silently_pass(self):
        self.record()
        path, = (self.root / "state/pending").glob("*.json")
        path.write_text("{", encoding="utf8")
        self.ledger("pending", "check", "export", code=1)
        self.ledger("pending", "add", "export", "new", "x", "--impact", "y", "--source", "z", code=1)
        self.assertEqual("{", path.read_text(encoding="utf8"))

    def test_entrypoints_share_coverage_rules(self):
        core = ROOT / "plugins/devkit"
        for stage in ("discover", "architect", "dev", "uiux", "debug", "test", "review"):
            skill = (core / "skills" / stage / "SKILL.md").read_text(encoding="utf8")
            self.assertIn("references/requirement-coverage.md", skill, stage)
        self.assertIn("ledger pending", (core / "scripts/route.py").read_text(encoding="utf8"))
        self.assertIn("ledger pending", (ROOT / "platforms/rules.md").read_text(encoding="utf8"))

    def test_workspace_and_explicit_root(self):
        (self.root / ".ai/specs").mkdir(parents=True)
        self.record(self.root)
        self.assertIn("export/history", self.ledger("pending"))
        self.env["DEVKIT_LEDGER_ROOT"] = str(self.root)
        self.assertIn("export/history", self.ledger("pending", cwd=self.repo))
        self.ledger("pending", "resolve", "export", "history", "   ", "--source", "memo", code=2)
        self.ledger("pending", "check", "export", code=1)


if __name__ == "__main__":
    unittest.main()
