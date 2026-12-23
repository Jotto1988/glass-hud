import unittest
from unittest.mock import patch, MagicMock

from glasshud.shortcut import create_windows_desktop_shortcut, ShortcutError


class TestShortcut(unittest.TestCase):
    def test_refuses_cleanly_on_non_windows(self):
        with patch("platform.system", return_value="Linux"):
            with self.assertRaises(ShortcutError):
                create_windows_desktop_shortcut()

    def test_builds_a_powershell_command_targeting_pythonw_on_windows(self):
        with patch("platform.system", return_value="Windows"), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("pathlib.Path.mkdir"), \
             patch("subprocess.run") as run:
            run.return_value = MagicMock(returncode=0, stderr="")
            path = create_windows_desktop_shortcut(name="Glass HUD")
            self.assertTrue(str(path).endswith("Glass HUD.lnk"))
            args = run.call_args[0][0]
            self.assertEqual(args[0], "powershell")
            script = args[-1]
            self.assertIn("pythonw.exe", script)
            self.assertIn("-m glasshud.ui", script)

    def test_raises_shortcut_error_on_powershell_failure(self):
        with patch("platform.system", return_value="Windows"), \
             patch("pathlib.Path.exists", return_value=True), \
             patch("pathlib.Path.mkdir"), \
             patch("subprocess.run") as run:
            run.return_value = MagicMock(returncode=1, stderr="access denied")
            with self.assertRaises(ShortcutError):
                create_windows_desktop_shortcut()


if __name__ == "__main__":
    unittest.main()
