"""
Tests for glasshud.ollama against a fake `ollama` CLI (tests/fixtures/ollama)
that never touches the network — this sandbox can't reach ollama.com, and
even on a real machine we don't want tests downloading multi-GB models.
The fixture is simple enough to trust by inspection; what we're actually
verifying is glasshud's OWN control flow: does it correctly detect a
missing model, pull it, then run it — not whether ollama itself works.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glasshud import ollama

FIXTURES = Path(__file__).parent / "fixtures"


class TestOllamaWrapper(unittest.TestCase):
    def setUp(self):
        self.state_dir = Path(tempfile.mkdtemp())
        self.state_file = self.state_dir / "models.txt"
        self._old_path = os.environ.get("PATH", "")
        self._old_state = os.environ.get("FAKE_OLLAMA_STATE")
        os.environ["PATH"] = str(FIXTURES) + os.pathsep + self._old_path
        os.environ["FAKE_OLLAMA_STATE"] = str(self.state_file)

    def tearDown(self):
        os.environ["PATH"] = self._old_path
        if self._old_state is None:
            os.environ.pop("FAKE_OLLAMA_STATE", None)
        else:
            os.environ["FAKE_OLLAMA_STATE"] = self._old_state
        shutil.rmtree(self.state_dir, ignore_errors=True)

    def test_is_installed_true_with_fixture_on_path(self):
        self.assertTrue(ollama.is_installed())

    def test_is_installed_false_without_it_on_path(self):
        os.environ["PATH"] = self._old_path
        self.assertFalse(ollama.is_installed())

    def test_list_models_empty_when_none_pulled(self):
        self.assertEqual(ollama.list_models(), [])

    def test_ensure_model_pulls_when_missing(self):
        logs = []
        ok = ollama.ensure_model("llama3.2:3b", on_output=logs.append)
        self.assertTrue(ok)
        self.assertIn("llama3.2:3b", ollama.list_models())
        self.assertTrue(any("pulling it now" in line for line in logs))

    def test_ensure_model_survives_undecodable_bytes_in_pull_output(self):
        # Regression test for a real bug hit on Windows: ollama's pull
        # progress output contains bytes that aren't valid in the
        # default locale encoding (cp1252/"charmap"), which crashed the
        # pull entirely with a UnicodeDecodeError. The fake fixture emits
        # the same kind of byte deliberately (see tests/fixtures/ollama).
        logs = []
        ok = ollama.ensure_model("llama3.2:3b", on_output=logs.append)
        self.assertTrue(ok)
        self.assertIn("llama3.2:3b", ollama.list_models())

    def test_ensure_model_forces_cpu_only_when_env_overlay_given(self):
        # Regression test for a real bug hit on Windows: Ollama tried to
        # use a too-old/driver-mismatched GPU for a tier we'd already
        # decided was CPU-only, and crashed with a CUDA/PTX error.
        # OLLAMA_LLM_LIBRARY=cpu is the variable that actually prevents
        # it (confirmed live after CUDA_VISIBLE_DEVICES alone wasn't
        # enough); CUDA_VISIBLE_DEVICES is still passed alongside it.
        logs = []
        ollama.ensure_model("llama3.2:3b", on_output=logs.append,
                             env={"OLLAMA_LLM_LIBRARY": "cpu", "CUDA_VISIBLE_DEVICES": ""})
        self.assertIn("OLLAMA_LLM_LIBRARY=cpu", logs)
        self.assertIn("CUDA_VISIBLE_DEVICES=", logs)

    def test_ensure_model_leaves_env_untouched_without_overlay(self):
        logs = []
        ollama.ensure_model("llama3.2:3b", on_output=logs.append)
        self.assertIn("CUDA_VISIBLE_DEVICES=<unset>", logs)
        self.assertIn("OLLAMA_LLM_LIBRARY=<unset>", logs)

    def test_ensure_model_skips_pull_when_already_present(self):
        self.state_file.write_text("llama3.2:3b\n")
        logs = []
        ok = ollama.ensure_model("llama3.2:3b", on_output=logs.append)
        self.assertTrue(ok)
        # our own "pulling it now" message is only emitted on the pull path
        self.assertFalse(any("pulling it now" in line for line in logs))

    def test_run_query_returns_zero_on_success(self):
        self.state_file.write_text("llama3.2:3b\n")
        code = ollama.run_query("llama3.2:3b", "hello")
        self.assertEqual(code, 0)

    def test_run_query_propagates_nonzero_exit(self):
        self.state_file.write_text("llama3.2:3b\n")
        code = ollama.run_query("llama3.2:3b", "__fail__")
        self.assertNotEqual(code, 0)


class TestEnsureServerEnv(unittest.TestCase):
    """Regression tests for the real bug a CPU-only env override alone
    didn't fix: Ollama runs as a standing background server (a Windows
    tray app/service, in the normal case) that starts once and keeps
    running — our own subprocess's env never reaches it. ensure_server_env
    must actually restart that server under the override, not just set
    an env var on our side and hope."""

    def test_noop_when_no_override_requested(self):
        # A GPU-capable tier passes env=None: whatever server is already
        # running (if any) must be left alone, untouched.
        with patch("glasshud.ollama._server_responding") as responding, \
             patch("subprocess.Popen") as popen:
            ollama.ensure_server_env(None)
            responding.assert_not_called()
            popen.assert_not_called()

    def test_restarts_an_already_running_server_under_the_override(self):
        with patch("glasshud.ollama._server_responding",
                   side_effect=[True, False, True]) as responding, \
             patch("glasshud.ollama._stop_running_server") as stop, \
             patch("subprocess.Popen") as popen:
            ollama.ensure_server_env({"CUDA_VISIBLE_DEVICES": ""})
            stop.assert_called_once()
            popen.assert_called_once()
            args, kwargs = popen.call_args
            self.assertEqual(args[0], ["ollama", "serve"])
            self.assertEqual(kwargs["env"]["CUDA_VISIBLE_DEVICES"], "")
            self.assertGreaterEqual(responding.call_count, 2)

    def test_starts_a_server_even_if_none_was_running(self):
        with patch("glasshud.ollama._server_responding",
                   side_effect=[False, True]), \
             patch("glasshud.ollama._stop_running_server") as stop, \
             patch("subprocess.Popen") as popen:
            ollama.ensure_server_env({"CUDA_VISIBLE_DEVICES": ""})
            stop.assert_not_called()
            popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
