import unittest
from unittest.mock import Mock, call, patch

from windows_support import WindowsConsole, cursor_to_cell


class CursorToCellTests(unittest.TestCase):
    def test_maps_client_area_to_terminal_cells(self) -> None:
        self.assertEqual(
            cursor_to_cell(500, 300, 100, 100, 800, 400, 80, 24),
            (40, 12),
        )

    def test_clamps_cursor_outside_client_area(self) -> None:
        self.assertEqual(
            cursor_to_cell(0, 0, 100, 100, 800, 400, 80, 24),
            (0, 0),
        )
        self.assertEqual(
            cursor_to_cell(900, 500, 100, 100, 800, 400, 80, 24),
            (79, 23),
        )

    def test_rejects_invalid_dimensions(self) -> None:
        self.assertIsNone(cursor_to_cell(1, 1, 0, 0, 0, 400, 80, 24))
        self.assertIsNone(cursor_to_cell(1, 1, 0, 0, 800, 0, 80, 24))
        self.assertIsNone(cursor_to_cell(1, 1, 0, 0, 800, 400, 0, 24))
        self.assertIsNone(cursor_to_cell(1, 1, 0, 0, 800, 400, 80, 0))


class WindowsDllTests(unittest.TestCase):
    def test_loads_kernel32_and_user32(self) -> None:
        kernel32 = Mock()
        user32 = Mock()

        with patch(
            "ctypes.WinDLL",
            create=True,
            side_effect=[kernel32, user32],
        ) as win_dll:
            WindowsConsole()

        self.assertEqual(
            win_dll.call_args_list,
            [
                call("kernel32", use_last_error=True),
                call("user32", use_last_error=True),
            ],
        )


class FakeKernel32:
    def __init__(self) -> None:
        self.original_mode = 1
        self.set_modes: list[tuple[int, int]] = []
        self.fail_cursor = False
        self.console_window = 456
        self.foreground_window = 456
        self.unavailable_windows: set[int] = set()

    def GetStdHandle(self, handle: int) -> int:
        if handle != -11:
            raise AssertionError(handle)
        return 123

    def GetConsoleMode(self, handle: int, mode_pointer) -> int:
        if handle != 123:
            return 0
        mode_pointer._obj.value = self.original_mode
        return 1

    def SetConsoleMode(self, handle: int, mode: int) -> int:
        self.set_modes.append((handle, mode))
        return 1

    def GetConsoleWindow(self) -> int:
        return self.console_window

    def GetForegroundWindow(self) -> int:
        return self.foreground_window

    def GetCursorPos(self, point_pointer) -> int:
        if self.fail_cursor:
            return 0
        point_pointer._obj.x = 500
        point_pointer._obj.y = 300
        return 1

    def GetClientRect(self, window: int, rect_pointer) -> int:
        if window in self.unavailable_windows:
            return 0
        rect_pointer._obj.left = 0
        rect_pointer._obj.top = 0
        rect_pointer._obj.right = 800
        rect_pointer._obj.bottom = 400
        return 1

    def ClientToScreen(self, window: int, point_pointer) -> int:
        if window in self.unavailable_windows:
            return 0
        point_pointer._obj.x = 100
        point_pointer._obj.y = 100
        return 1

    def GetConsoleScreenBufferInfo(self, handle: int, info_pointer) -> int:
        if handle != 123:
            return 0
        window_rect = info_pointer._obj.srWindow
        window_rect.Left = 0
        window_rect.Top = 0
        window_rect.Right = 79
        window_rect.Bottom = 23
        return 1


class WindowsConsoleTests(unittest.TestCase):
    def test_enable_and_close_restore_console_mode(self) -> None:
        kernel32 = FakeKernel32()
        console = WindowsConsole(kernel32=kernel32, user32=kernel32)

        console.enable()
        self.assertEqual(kernel32.set_modes[-1], (123, 5))

        console.close()
        self.assertEqual(kernel32.set_modes[-1], (123, 1))

    def test_snapshot_returns_terminal_and_mouse_coordinates(self) -> None:
        kernel32 = FakeKernel32()
        console = WindowsConsole(kernel32=kernel32, user32=kernel32)
        console.enable()

        self.assertEqual(console.snapshot(), (80, 24, 40, 12))
        console.close()

    def test_snapshot_falls_back_to_foreground_window(self) -> None:
        kernel32 = FakeKernel32()
        kernel32.foreground_window = 789
        kernel32.unavailable_windows.add(456)
        console = WindowsConsole(kernel32=kernel32, user32=kernel32)
        console.enable()

        self.assertEqual(console.snapshot(), (80, 24, 40, 12))
        console.close()

    def test_snapshot_requires_enabled_console(self) -> None:
        api = FakeKernel32()
        console = WindowsConsole(kernel32=api, user32=api)

        self.assertIsNone(console.snapshot())

    def test_snapshot_handles_cursor_api_failure(self) -> None:
        kernel32 = FakeKernel32()
        kernel32.fail_cursor = True
        console = WindowsConsole(kernel32=kernel32, user32=kernel32)
        console.enable()

        self.assertIsNone(console.snapshot())
        console.close()


if __name__ == "__main__":
    unittest.main()
