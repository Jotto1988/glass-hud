import unittest
from unittest.mock import patch

from glasshud.procutil import no_new_console_kwargs

# These subprocess attributes only exist on a Windows build of Python,
# so this test (which runs on any OS) can't reference the real ones —
# these are Windows's own documented values, used only to patch them in.
_CREATE_NO_WINDOW = 0x08000000
_STARTF_USESHOWWINDOW = 0x00000001
_SW_HIDE = 0


class _FakeStartupInfo:
    def __init__(self):
        self.dwFlags = 0
        self.wShowWindow = None


class TestProcutil(unittest.TestCase):
    def test_empty_on_non_windows(self):
        with patch("platform.system", return_value="Linux"):
            self.assertEqual(no_new_console_kwargs(), {})

    def test_create_no_window_on_windows(self):
        with patch("platform.system", return_value="Windows"), \
             patch("subprocess.CREATE_NO_WINDOW", _CREATE_NO_WINDOW, create=True), \
             patch("subprocess.STARTF_USESHOWWINDOW", _STARTF_USESHOWWINDOW, create=True), \
             patch("subprocess.SW_HIDE", _SW_HIDE, create=True), \
             patch("subprocess.STARTUPINFO", _FakeStartupInfo, create=True):
            kwargs = no_new_console_kwargs()
            self.assertEqual(kwargs["creationflags"], _CREATE_NO_WINDOW)
            startupinfo = kwargs["startupinfo"]
            self.assertTrue(startupinfo.dwFlags & _STARTF_USESHOWWINDOW)
            self.assertEqual(startupinfo.wShowWindow, _SW_HIDE)


if __name__ == "__main__":
    unittest.main()
