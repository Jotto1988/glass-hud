import unittest
from unittest.mock import MagicMock, patch

import glasshud.procutil as procutil
from glasshud.procutil import ensure_hidden_console, no_new_console_kwargs


class TestNoNewConsoleKwargs(unittest.TestCase):
    def test_always_empty(self):
        # Deliberately a no-op now — see procutil.py's module docstring
        # for why (the real fix moved to ensure_hidden_console).
        with patch("platform.system", return_value="Windows"):
            self.assertEqual(no_new_console_kwargs(), {})
        with patch("platform.system", return_value="Linux"):
            self.assertEqual(no_new_console_kwargs(), {})


class TestEnsureHiddenConsole(unittest.TestCase):
    def setUp(self):
        # _console_ensured is deliberately process-global (do this once,
        # ever, per process) so it must be reset between tests too.
        procutil._console_ensured = False

    def test_noop_on_non_windows(self):
        with patch("platform.system", return_value="Linux"), \
             patch("ctypes.windll", create=True) as windll:
            ensure_hidden_console()
            windll.kernel32.GetConsoleWindow.assert_not_called()

    def test_allocates_and_hides_when_no_console_exists(self):
        fake_windll = MagicMock()
        fake_windll.kernel32.GetConsoleWindow.side_effect = [0, 4321]
        with patch("platform.system", return_value="Windows"), \
             patch("ctypes.windll", fake_windll, create=True):
            ensure_hidden_console()
            fake_windll.kernel32.AllocConsole.assert_called_once()
            fake_windll.user32.ShowWindow.assert_called_once_with(4321, 0)

    def test_leaves_an_existing_console_alone(self):
        # Critical: if the process already has a REAL console (the CLI
        # case), this must never touch it — hiding it would hide the
        # user's own terminal window.
        fake_windll = MagicMock()
        fake_windll.kernel32.GetConsoleWindow.return_value = 1234
        with patch("platform.system", return_value="Windows"), \
             patch("ctypes.windll", fake_windll, create=True):
            ensure_hidden_console()
            fake_windll.kernel32.AllocConsole.assert_not_called()
            fake_windll.user32.ShowWindow.assert_not_called()

    def test_only_runs_once_per_process(self):
        fake_windll = MagicMock()
        fake_windll.kernel32.GetConsoleWindow.side_effect = [0, 4321]
        with patch("platform.system", return_value="Windows"), \
             patch("ctypes.windll", fake_windll, create=True):
            ensure_hidden_console()
            ensure_hidden_console()
            fake_windll.kernel32.AllocConsole.assert_called_once()


if __name__ == "__main__":
    unittest.main()
