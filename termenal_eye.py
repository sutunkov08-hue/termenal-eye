#!/usr/bin/env python3
from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import dataclass

SGR_MOUSE_RE = re.compile(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
INCOMPLETE_SGR_RE = re.compile(rb"\x1b\[<[\d;]*\Z")


@dataclass(frozen=True)
class MouseEvent:
    x: int
    y: int
    button: int
    release: bool


class InputParser:
    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, data: bytes) -> tuple[list[MouseEvent], bool]:
        self._buffer += data
        events: list[MouseEvent] = []
        quit_requested = False

        while self._buffer:
            if self._buffer.startswith(b"q"):
                quit_requested = True
                self._buffer = self._buffer[1:]
                continue

            if self._buffer[0] != 0x1B:
                self._buffer = self._buffer[1:]
                continue

            if len(self._buffer) == 1:
                break

            if self._buffer[1:2] != b"[":
                self._buffer = self._buffer[1:]
                continue

            if len(self._buffer) == 2:
                break

            if self._buffer[2:3] != b"<":
                self._buffer = self._buffer[1:]
                continue

            match = SGR_MOUSE_RE.match(self._buffer)
            if match:
                events.append(
                    MouseEvent(
                        x=int(match.group(2)),
                        y=int(match.group(3)),
                        button=int(match.group(1)),
                        release=match.group(4) == b"m",
                    )
                )
                self._buffer = self._buffer[match.end() :]
                continue

            if INCOMPLETE_SGR_RE.fullmatch(self._buffer):
                break

            self._buffer = self._buffer[1:]

        return events, quit_requested


def clamp(value: int, lower: int, upper: int) -> int:
    return max(lower, min(value, upper))


def pupil_offset(
    mouse_x: int,
    mouse_y: int,
    center_x: int,
    center_y: int,
    max_offset_x: int,
    max_offset_y: int,
) -> tuple[int, int]:
    offset_x = 0
    offset_y = 0
    if center_x > 0:
        offset_x = round((mouse_x - center_x) / center_x * max_offset_x)
    if center_y > 0:
        offset_y = round((mouse_y - center_y) / center_y * max_offset_y)
    return (
        clamp(offset_x, -max_offset_x, max_offset_x),
        clamp(offset_y, -max_offset_y, max_offset_y),
    )


def render_eye(width: int, height: int, mouse_x: int, mouse_y: int) -> list[str]:
    if width <= 0 or height <= 0:
        return []

    screen = [[" " for _ in range(width)] for _ in range(height)]
    if width < 24 or height < 9:
        message = "Terminal too small"
        message = message[:width]
        row = height // 2
        start = max(0, (width - len(message)) // 2)
        screen[row][start : start + len(message)] = message
        return ["".join(line).rstrip() for line in screen]

    center_x = width // 2
    center_y = height // 2
    radius_x = min(12, (width - 4) // 2)
    radius_y = min(4, max(2, (height - 4) // 2))

    for offset_x in range(-radius_x, radius_x + 1):
        normalized_x = offset_x / radius_x
        offset_y = round(radius_y * (1 - normalized_x * normalized_x))
        corner = "*"
        if offset_x == -radius_x:
            corner = "<"
        elif offset_x == radius_x:
            corner = ">"
        for y in (center_y - offset_y, center_y + offset_y):
            if 0 <= y < height:
                screen[y][center_x + offset_x] = corner

    max_offset_x = max(1, radius_x - 3)
    max_offset_y = max(1, radius_y - 1)
    offset_x, offset_y = pupil_offset(
        mouse_x,
        mouse_y,
        center_x,
        center_y,
        max_offset_x,
        max_offset_y,
    )
    pupil_x = center_x + offset_x
    pupil_y = center_y + offset_y

    for delta_y in (-1, 0, 1):
        for delta_x in (-1, 0, 1):
            if abs(delta_x) + abs(delta_y) > 1:
                continue
            x = pupil_x + delta_x
            y = pupil_y + delta_y
            if 0 <= x < width and 0 <= y < height and screen[y][x] == " ":
                screen[y][x] = "@" if delta_x == 0 and delta_y == 0 else "o"

    status = f" mouse: {mouse_x},{mouse_y} | move the mouse, q: quit "
    status = status[:width]
    screen[-1][: len(status)] = status
    return ["".join(line).rstrip() for line in screen]


def format_frame(lines: list[str]) -> str:
    return "".join(
        f"\x1b[{row};1H{line}\x1b[K" for row, line in enumerate(lines, start=1)
    )


def main_posix() -> int:
    import select
    import termios
    import tty

    input_fd = sys.stdin.fileno()
    original_mode = termios.tcgetattr(input_fd)
    parser = InputParser()
    size = shutil.get_terminal_size()
    mouse_x = size.columns // 2
    mouse_y = size.lines // 2
    rendered_size: tuple[int, int] | None = None

    try:
        tty.setcbreak(input_fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?1006h\x1b[?1003h")
        sys.stdout.flush()

        while True:
            size = shutil.get_terminal_size()
            current_size = (size.columns, size.lines)
            if current_size != rendered_size:
                lines = render_eye(size.columns, size.lines, mouse_x, mouse_y)
                sys.stdout.write(format_frame(lines))
                sys.stdout.flush()
                rendered_size = current_size

            ready, _, _ = select.select([input_fd], [], [], 0.1)
            if not ready:
                continue

            data = os.read(input_fd, 1024)
            if not data:
                break

            events, quit_requested = parser.feed(data)
            if quit_requested:
                break

            if events:
                last_event = events[-1]
                mouse_x = last_event.x
                mouse_y = last_event.y
                lines = render_eye(size.columns, size.lines, mouse_x, mouse_y)
                sys.stdout.write(format_frame(lines))
                sys.stdout.flush()
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(input_fd, termios.TCSADRAIN, original_mode)
        sys.stdout.write(
            "\x1b[0m\x1b[?1003l\x1b[?1002l\x1b[?1006l"
            "\x1b[?25h\x1b[?1049l"
        )
        sys.stdout.flush()

    return 0


def main_windows() -> int:
    import time

    import msvcrt

    from windows_support import WindowsConsole

    console = WindowsConsole()
    rendered: tuple[int, int, int, int] | None = None
    entered = False

    try:
        console.enable()
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()
        entered = True

        while True:
            if msvcrt.kbhit():
                key = msvcrt.getwch()
                if key in ("q", "Q", "\x03"):
                    break
                if key in ("\x00", "\xe0") and msvcrt.kbhit():
                    msvcrt.getwch()

            snapshot = console.snapshot()
            if snapshot is None:
                size = shutil.get_terminal_size()
                snapshot = (
                    size.columns,
                    size.lines,
                    size.columns // 2,
                    size.lines // 2,
                )

            if snapshot != rendered:
                columns, rows, mouse_x, mouse_y = snapshot
                lines = render_eye(columns, rows, mouse_x, mouse_y)
                sys.stdout.write(format_frame(lines))
                sys.stdout.flush()
                rendered = snapshot

            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if entered:
                sys.stdout.write("\x1b[0m\x1b[?25h\x1b[?1049l")
                sys.stdout.flush()
        finally:
            console.close()

    return 0


def main() -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("termenal-eye requires an interactive terminal", file=sys.stderr)
        return 1

    if os.name == "nt":
        return main_windows()
    return main_posix()


if __name__ == "__main__":
    raise SystemExit(main())
