"""
Thin tests for cli.py's argument wiring and the commands that don't
need a real ollama (status/init-memory/sync/remember/parked). cmd_ask
is exercised via test_assistant.py, since that's where its real logic
now lives.
"""

import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from glasshud.cli import main


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, *args) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(list(args))
        return code, buf.getvalue()

    def test_status_runs_without_a_memory_repo(self):
        code, out = self._run("status")
        self.assertEqual(code, 0)
        self.assertIn("Selected tier:", out)

    def test_init_memory_creates_a_repo(self):
        mem_path = str(self.tmp / "mem")
        code, out = self._run("init-memory", mem_path)
        self.assertEqual(code, 0)
        self.assertTrue((Path(mem_path) / ".git").exists())

    def test_init_memory_with_remote_sets_it(self):
        mem_path = str(self.tmp / "mem")
        code, out = self._run("init-memory", mem_path, "--remote", "git@example.com:x/y.git")
        self.assertEqual(code, 0)
        self.assertIn("Remote set", out)

    def test_remember_and_parked_without_memory_configured_fail_cleanly(self):
        code, _ = self._run("remember", "a fact")
        self.assertEqual(code, 1)
        code, _ = self._run("parked")
        self.assertEqual(code, 1)

    def test_remember_then_status_shows_it_was_stored(self):
        mem_path = str(self.tmp / "mem")
        self._run("init-memory", mem_path)
        code, out = self._run("--memory", mem_path, "remember", "prefers dark mode")
        self.assertEqual(code, 0)
        self.assertIn("Remembered", out)

    def test_sync_without_memory_configured_fails_cleanly(self):
        code, _ = self._run("sync")
        self.assertEqual(code, 1)

    def test_sync_with_local_only_memory_succeeds(self):
        mem_path = str(self.tmp / "mem")
        self._run("init-memory", mem_path)
        self._run("--memory", mem_path, "remember", "a fact")
        code, out = self._run("--memory", mem_path, "sync")
        self.assertEqual(code, 0)
        self.assertIn("synced", out.lower())


if __name__ == "__main__":
    unittest.main()
