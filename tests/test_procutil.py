import unittest
from unittest.mock import patch

from glasshud.procutil import no_new_console_kwargs

# subprocess.CREATE_NO_WINDOW only exists as an attribute on a Windows
# build of Python, so this test (which runs on any OS) can't reference
# it directly — it's Windows's own documented value for that flag.
_CREATE_NO_WINDOW = 0x08000000


class TestProcutil(unittest.TestCase):
    def test_empty_on_non_windows(self):
        with patch("platform.system", return_value="Linux"):
            self.assertEqual(no_new_console_kwargs(), {})

    def test_create_no_window_on_windows(self):
        with patch("platform.system", return_value="Windows"), \
             patch("subprocess.CREATE_NO_WINDOW", _CREATE_NO_WINDOW, create=True):
            self.assertEqual(
                no_new_console_kwargs(),
                {"creationflags": _CREATE_NO_WINDOW},
            )


if __name__ == "__main__":
    unittest.main()
