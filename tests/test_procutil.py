import unittest
from unittest.mock import patch

from glasshud.procutil import no_new_console_kwargs

# subprocess.DETACHED_PROCESS only exists as an attribute on a Windows
# build of Python, so this test (which runs on any OS) can't reference
# it directly — it's Windows's own documented value for that flag.
_DETACHED_PROCESS = 0x00000008


class TestProcutil(unittest.TestCase):
    def test_empty_on_non_windows(self):
        with patch("platform.system", return_value="Linux"):
            self.assertEqual(no_new_console_kwargs(), {})

    def test_detached_process_on_windows(self):
        with patch("platform.system", return_value="Windows"), \
             patch("subprocess.DETACHED_PROCESS", _DETACHED_PROCESS, create=True):
            self.assertEqual(
                no_new_console_kwargs(),
                {"creationflags": _DETACHED_PROCESS},
            )


if __name__ == "__main__":
    unittest.main()
