"""
Thin tests for cli.py's argument wiring and the commands that don't
need a real ollama (status/init-memory/sync/remember/parked). cmd_ask
is exercised via test_assistant.py, since that's where its real logic
now lives.
"""

import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from glasshud import config
from glasshud.cli import main


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        # cmd_init_memory now persists a default memory path (so later
        # commands don't need --memory every time) — redirect that
        # config file away from the real home directory for tests.
        self._config_patch = patch.object(config, "CONFIG_FILE", self.tmp / "config.json")
        self._config_patch.start()
        self._old_memory_env = os.environ.pop(config.MEMORY_ENV_VAR, None)

    def tearDown(self):
        self._config_patch.stop()
        if self._old_memory_env is not None:
            os.environ[config.MEMORY_ENV_VAR] = self._old_memory_env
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

    def test_init_memory_is_remembered_as_the_default_for_later_commands(self):
        # Regression test: a user ran `init-memory` then `sync` with no
        # --memory and no env var, and got "no memory repo configured" —
        # init-memory should set what it just created as the default.
        mem_path = str(self.tmp / "mem")
        self._run("init-memory", mem_path)

        code, out = self._run("remember", "a fact with no --memory flag")
        self.assertEqual(code, 0, out)

        code, out = self._run("sync")
        self.assertEqual(code, 0, out)
        self.assertIn("synced", out.lower())

    def test_env_var_overrides_the_persisted_default(self):
        first = str(self.tmp / "first")
        second = str(self.tmp / "second")
        self._run("init-memory", first)
        os.environ[config.MEMORY_ENV_VAR] = second
        try:
            code, out = self._run("init-memory", second)  # creates the second repo too
            self.assertEqual(code, 0, out)
            code, out = self._run("remember", "goes to the env-var repo")
            self.assertEqual(code, 0, out)
        finally:
            os.environ.pop(config.MEMORY_ENV_VAR, None)
        self.assertTrue((Path(second) / "memory" / "facts.jsonl").read_text().strip())


if __name__ == "__main__":
    unittest.main()
