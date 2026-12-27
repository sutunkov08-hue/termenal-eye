from __future__ import annotations

import ctypes

STD_OUTPUT_HANDLE = -11
ENABLE_PROCESSED_OUTPUT = 0x0001
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int32), ("y", ctypes.c_int32)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_int32),
        ("top", ctypes.c_int32),
        ("right", ctypes.c_int32),
        ("bottom", ctypes.c_int32),
    ]


class COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_int16), ("Y", ctypes.c_int16)]


class SMALL_RECT(ctypes.Structure):
    _fields_ = [
        ("Left", ctypes.c_int16),
        ("Top", ctypes.c_int16),
        ("Right", ctypes.c_int16),
        ("Bottom", ctypes.c_int16),
    ]


class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", COORD),
        ("dwCursorPosition", COORD),
        ("wAttributes", ctypes.c_uint16),
        ("srWindow", SMALL_RECT),
        ("dwMaximumWindowSize", COORD),
    ]


def cursor_to_cell(
    cursor_x: int,
    cursor_y: int,
    client_left: int,
    client_top: int,
    client_width: int,
    client_height: int,
    columns: int,
    rows: int,
) -> tuple[int, int] | None:
    if client_width <= 0 or client_height <= 0 or columns <= 0 or rows <= 0:
        return None

    x = (cursor_x - client_left) * columns // client_width
    y = (cursor_y - client_top) * rows // client_height
    return (
        max(0, min(x, columns - 1)),
        max(0, min(y, rows - 1)),
    )


class WindowsConsole:
    def __init__(self, kernel32=None, user32=None) -> None:
        if kernel32 is None:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._configure_kernel32_signatures(kernel32)
        if user32 is None:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            self._configure_user32_signatures(user32)
        self._kernel32 = kernel32
        self._user32 = user32
        self._output_handle = None
        self._original_mode: int | None = None

    def _configure_kernel32_signatures(self, kernel32) -> None:
        kernel32.GetStdHandle.argtypes = [ctypes.c_int32]
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        kernel32.GetConsoleMode.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        kernel32.GetConsoleMode.restype = ctypes.c_int
        kernel32.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.SetConsoleMode.restype = ctypes.c_int
        kernel32.GetConsoleWindow.argtypes = []
        kernel32.GetConsoleWindow.restype = ctypes.c_void_p
        kernel32.GetConsoleScreenBufferInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(CONSOLE_SCREEN_BUFFER_INFO),
        ]
        kernel32.GetConsoleScreenBufferInfo.restype = ctypes.c_int

    def _configure_user32_signatures(self, user32) -> None:
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        user32.GetCursorPos.restype = ctypes.c_int
        user32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
        user32.GetClientRect.restype = ctypes.c_int
        user32.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.POINTER(POINT)]
        user32.ClientToScreen.restype = ctypes.c_int

    def enable(self) -> None:
        if self._original_mode is not None:
            return

        self._output_handle = self._kernel32.GetStdHandle(STD_OUTPUT_HANDLE)
        if not self._output_handle:
            raise RuntimeError("Could not get console output handle")

        mode = ctypes.c_uint32()
        if not self._kernel32.GetConsoleMode(self._output_handle, ctypes.byref(mode)):
            raise RuntimeError("Could not get console mode")

        self._original_mode = mode.value
        requested_mode = (
            self._original_mode
            | ENABLE_PROCESSED_OUTPUT
            | ENABLE_VIRTUAL_TERMINAL_PROCESSING
        )
        if not self._kernel32.SetConsoleMode(self._output_handle, requested_mode):
            self._original_mode = None
            raise RuntimeError("Could not enable virtual terminal output")

    def close(self) -> None:
        if self._original_mode is None or self._output_handle is None:
            return
        self._kernel32.SetConsoleMode(self._output_handle, self._original_mode)
        self._original_mode = None

    def snapshot(self) -> tuple[int, int, int, int] | None:
        if self._output_handle is None:
            return None

        cursor = POINT()
        if not self._user32.GetCursorPos(ctypes.byref(cursor)):
            return None

        info = CONSOLE_SCREEN_BUFFER_INFO()
        if not self._kernel32.GetConsoleScreenBufferInfo(
            self._output_handle, ctypes.byref(info)
        ):
            return None

        columns = info.srWindow.Right - info.srWindow.Left + 1
        rows = info.srWindow.Bottom - info.srWindow.Top + 1
        if columns <= 0 or rows <= 0:
            return None

        console_window = self._kernel32.GetConsoleWindow()
        foreground_window = self._user32.GetForegroundWindow()
        for window in dict.fromkeys((console_window, foreground_window)):
            if not window:
                continue
            cell = self._cursor_cell_for_window(window, cursor, columns, rows)
            if cell is not None:
                return columns, rows, cell[0], cell[1]
        return None

    def _cursor_cell_for_window(
        self,
        window: int,
        cursor: POINT,
        columns: int,
        rows: int,
    ) -> tuple[int, int] | None:
        client = RECT()
        if not self._user32.GetClientRect(window, ctypes.byref(client)):
            return None

        client_width = client.right - client.left
        client_height = client.bottom - client.top
        if client_width <= 0 or client_height <= 0:
            return None

        origin = POINT()
        if not self._user32.ClientToScreen(window, ctypes.byref(origin)):
            return None

        return cursor_to_cell(
            cursor.x,
            cursor.y,
            origin.x,
            origin.y,
            client_width,
            client_height,
            columns,
            rows,
        )
