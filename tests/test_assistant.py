"""
Tests for assistant.ask() against the same fake `ollama` fixture used by
test_ollama.py. This is the ONE place the CLI and the desktop UI both
call, so a regression here would hit both — worth its own direct test
rather than trusting it by inspection.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glasshud import assistant

FIXTURES = Path(__file__).parent / "fixtures"


class TestAsk(unittest.TestCase):
    def setUp(self):
        self.state_dir = Path(tempfile.mkdtemp())
        self.state_file = self.state_dir / "models.txt"
        self._old_path = os.environ.get("PATH", "")
        self._old_state = os.environ.get("FAKE_OLLAMA_STATE")
        os.environ["PATH"] = str(FIXTURES) + os.pathsep + self._old_path
        os.environ["FAKE_OLLAMA_STATE"] = str(self.state_file)
        # ensure_server_env's restart-and-wait control flow is its own
        # mocked test suite in test_ollama.py; here it would otherwise
        # spend real wall-clock time polling a port nothing listens on
        # in this sandbox (the fake fixture has no "serve" subcommand).
        self._server_env_patch = patch("glasshud.assistant.ollama.ensure_server_env")
        self._server_env_patch.start()

    def tearDown(self):
        self._server_env_patch.stop()
        os.environ["PATH"] = self._old_path
        if self._old_state is None:
            os.environ.pop("FAKE_OLLAMA_STATE", None)
        else:
            os.environ["FAKE_OLLAMA_STATE"] = self._old_state
        shutil.rmtree(self.state_dir, ignore_errors=True)

    def test_ask_pulls_model_then_returns_answer(self):
        result = assistant.ask("what tier am I running?")
        self.assertIsNone(result.error)
        self.assertIn("response to: ", result.answer)
        self.assertIsNotNone(result.tier)
        self.assertIsNotNone(result.hw)

    def test_ask_reports_error_on_nonzero_exit(self):
        # The fake fixture's "run" subcommand treats the literal question
        # "__fail__" as a forced failure. assistant.ask() normally sends a
        # prompt wrapped with tier context (prompt.build_prompt), not the
        # raw question, so patch that wrapping to surface the fixture's
        # failure path end-to-end and confirm it becomes an AskResult.error.
        with patch("glasshud.assistant.build_prompt", return_value="__fail__"):
            result = assistant.ask("anything")
        self.assertIsNone(result.answer)
        self.assertIsNotNone(result.error)

    def test_ask_reports_ollama_not_installed(self):
        os.environ["PATH"] = self._old_path  # fixture removed from PATH
        result = assistant.ask("anything")
        self.assertIsNotNone(result.error)
        self.assertIn("isn't installed", result.error)


if __name__ == "__main__":
    unittest.main()
