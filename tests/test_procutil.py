import unittest
from unittest.mock import patch

from glasshud.procutil import no_new_console_kwargs

# subprocess.DETACHED_PROCESS / CREATE_NO_WINDOW only exist as attributes
# on a Windows build of Python, so this test (which runs on any OS)
# can't reference them directly — these are Windows's own documented
# values for those flags.
_DETACHED_PROCESS = 0x00000008
_CREATE_NO_WINDOW = 0x08000000


class TestProcutil(unittest.TestCase):
    def test_empty_on_non_windows(self):
        with patch("platform.system", return_value="Linux"):
            self.assertEqual(no_new_console_kwargs(), {})

    def test_combines_detached_process_and_create_no_window_on_windows(self):
        with patch("platform.system", return_value="Windows"), \
             patch("subprocess.DETACHED_PROCESS", _DETACHED_PROCESS, create=True), \
             patch("subprocess.CREATE_NO_WINDOW", _CREATE_NO_WINDOW, create=True):
            self.assertEqual(
                no_new_console_kwargs(),
                {"creationflags": _DETACHED_PROCESS | _CREATE_NO_WINDOW},
            )


if __name__ == "__main__":
    unittest.main()
