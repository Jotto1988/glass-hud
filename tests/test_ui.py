"""
Tests for glasshud.ui.Api — the bridge the desktop window's JS calls
into. These exercise it exactly like the page does (plain method calls
returning JSON-able dicts), without needing pywebview installed or an
actual window: `webview` is only imported inside ui.main(), never at
module level, specifically so this is possible.
"""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glasshud import config, ui
from glasshud.memory import GitMemory

FIXTURES = Path(__file__).parent / "fixtures"


class TestApi(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        # Api reads/writes a small config file (shared with the CLI)
        # under the real home directory by default — redirect that into
        # our temp dir so tests never touch the actual machine running
        # them.
        self._config_patch = patch.object(config, "CONFIG_FILE", self.tmp / "config.json")
        self._config_patch.start()
        self._server_env_patch = patch("glasshud.assistant.ollama.ensure_server_env")
        self._server_env_patch.start()

        self.state_file = self.tmp / "models.txt"
        self._old_path = os.environ.get("PATH", "")
        self._old_state = os.environ.get("FAKE_OLLAMA_STATE")
        self._old_memory_env = os.environ.pop(config.MEMORY_ENV_VAR, None)
        os.environ["PATH"] = str(FIXTURES) + os.pathsep + self._old_path
        os.environ["FAKE_OLLAMA_STATE"] = str(self.state_file)

    def tearDown(self):
        self._config_patch.stop()
        self._server_env_patch.stop()
        os.environ["PATH"] = self._old_path
        if self._old_state is None:
            os.environ.pop("FAKE_OLLAMA_STATE", None)
        else:
            os.environ["FAKE_OLLAMA_STATE"] = self._old_state
        if self._old_memory_env is not None:
            os.environ[config.MEMORY_ENV_VAR] = self._old_memory_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_status_without_memory_configured(self):
        api = ui.Api()
        s = api.status()
        self.assertFalse(s["memory"]["configured"])
        self.assertIn("name", s["tier"])
        self.assertIn("cpu_cores", s["hw"])
        self.assertEqual(s["parked"], [])

    def test_ask_round_trips_to_assistant(self):
        api = ui.Api()
        result = api.ask("what tier am I running?")
        self.assertIsNone(result["error"])
        self.assertIn("response to: ", result["answer"])

    def test_remember_without_memory_configured_is_a_clean_error(self):
        api = ui.Api()
        result = api.remember("some fact")
        self.assertIsNotNone(result["error"])

    def test_setup_memory_then_remember_and_status_reflect_it(self):
        api = ui.Api()
        mem_path = str(self.tmp / "memrepo")
        setup_result = api.setup_memory(mem_path, None)
        self.assertIsNone(setup_result["error"])

        remember_result = api.remember("prefers dark mode")
        self.assertIsNone(remember_result["error"])

        s = api.status()
        self.assertTrue(s["memory"]["configured"])
        self.assertEqual(s["memory"]["fact_count"], 1)
        self.assertFalse(s["memory"]["has_remote"])

    def test_setup_memory_persists_across_api_instances(self):
        # Simulates reopening the desktop app later: a fresh Api()
        # instance should pick up the previously configured memory path
        # from the config file, not start blank again.
        mem_path = str(self.tmp / "memrepo")
        ui.Api().setup_memory(mem_path, None)

        second = ui.Api()
        s = second.status()
        self.assertTrue(s["memory"]["configured"])

    def test_sync_memory_without_setup_is_a_clean_error(self):
        api = ui.Api()
        result = api.sync_memory()
        self.assertIsNotNone(result["error"])


if __name__ == "__main__":
    unittest.main()
