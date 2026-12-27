import io
import sys
import unittest
from types import ModuleType
from unittest.mock import Mock, patch

from termenal_eye import main_windows


class MainWindowsTests(unittest.TestCase):
    def test_renders_and_exits_on_q(self) -> None:
        console = Mock()
        console.snapshot.return_value = (40, 12, 20, 6)
        msvcrt = ModuleType("msvcrt")
        key_checks = iter([False, True])
        msvcrt.kbhit = lambda: next(key_checks)
        msvcrt.getwch = lambda: "q"
        output = io.StringIO()

        with (
            patch.dict(sys.modules, {"msvcrt": msvcrt}),
            patch("windows_support.WindowsConsole", return_value=console),
            patch("time.sleep"),
            patch("sys.stdout", output),
        ):
            result = main_windows()

        self.assertEqual(result, 0)
        console.enable.assert_called_once_with()
        console.close.assert_called_once_with()
        self.assertIn("\x1b[?1049h", output.getvalue())
        self.assertIn("@", output.getvalue())
        self.assertIn("\x1b[?1049l", output.getvalue())


if __name__ == "__main__":
    unittest.main()
