#!/usr/bin/env python3
from __future__ import annotations

import math
import os
import re
import shutil
import sys
from dataclasses import dataclass

SGR_MOUSE_RE = re.compile(rb"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
INCOMPLETE_SGR_RE = re.compile(rb"\x1b\[<[\d;]*\Z")
BLINK_INTERVAL = 4.0
BLINK_DURATION = 0.24
CELL_COLORS = {
    ".": "\x1b[47m \x1b[0m",
    "1": "\x1b[44m \x1b[0m",
    "2": "\x1b[46m \x1b[0m",
    "0": "\x1b[40m \x1b[0m",
    "'": "\x1b[97m'\x1b[0m",
}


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


def blink_amount(elapsed: float) -> float:
    phase = elapsed % BLINK_INTERVAL
    if phase >= BLINK_DURATION:
        return 0.0
    return math.sin(math.pi * phase / BLINK_DURATION)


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


def render_eye(
    width: int,
    height: int,
    mouse_x: int,
    mouse_y: int,
    blink: float = 0.0,
) -> list[str]:
    if width <= 0 or height <= 0:
        return []

    screen = [[" " for _ in range(width)] for _ in range(height)]
    if width < 24 or height < 9:
        message = "!!!"
        message = message[:width]
        row = height // 2
        start = max(0, (width - len(message)) // 2)
        screen[row][start : start + len(message)] = message
        return ["".join(line).rstrip() for line in screen]

    blink = max(0.0, min(1.0, blink))
    center_x = width // 2
    center_y = max(1, height // 2 - 1)
    radius_x = min(20, (width - 4) // 2)
    radius_y = min(6, max(3, (height - 4) // 2))
    lash_offsets = sorted({
        -(radius_x * 3 // 4),
        -(radius_x // 2),
        -(radius_x // 4),
        0,
        radius_x // 4,
        radius_x // 2,
        radius_x * 3 // 4,
    })
    if blink >= 0.9:
        visible_radius_y = 0
    else:
        visible_radius_y = max(1, round(radius_y * (1.0 - blink)))

    if visible_radius_y == 0:
        for offset_x in range(-radius_x, radius_x + 1):
            if offset_x == -radius_x:
                char = "<"
            elif offset_x == radius_x:
                char = ">"
            else:
                char = "-"
            screen[center_y][center_x + offset_x] = char

        for offset_x in lash_offsets:
            x = center_x + offset_x
            if not 0 <= x < width:
                continue
            if 0 <= center_y - 1 < height - 1:
                screen[center_y - 1][x] = "'"
            if 0 <= center_y + 1 < height - 1:
                screen[center_y + 1][x] = "'"
    else:
        def eye_half_height(offset_x: int) -> int:
            normalized_x = offset_x / radius_x
            return round(visible_radius_y * (1 - normalized_x * normalized_x))

        def inside_eye(x: int, y: int) -> bool:
            offset_x = x - center_x
            offset_y = y - center_y
            if abs(offset_x) > radius_x:
                return False
            return abs(offset_y) <= eye_half_height(offset_x)

        for offset_x in range(-radius_x, radius_x + 1):
            offset_y = eye_half_height(offset_x)
            char = "*"
            if offset_x == -radius_x:
                char = "<"
            elif offset_x == radius_x:
                char = ">"
            for y in (center_y - offset_y, center_y + offset_y):
                if 0 <= y < height:
                    screen[y][center_x + offset_x] = char

        for y in range(center_y - visible_radius_y, center_y + visible_radius_y + 1):
            for x in range(center_x - radius_x, center_x + radius_x + 1):
                if (
                    0 <= x < width
                    and 0 <= y < height
                    and inside_eye(x, y)
                    and screen[y][x] == " "
                ):
                    screen[y][x] = "."

        iris_rx = max(2, round(visible_radius_y * 0.8))
        iris_ry = max(1, visible_radius_y - 2)
        max_offset_x = max(1, radius_x - iris_rx - 1)
        max_offset_y = max(1, visible_radius_y - iris_ry)
        offset_x, offset_y = pupil_offset(
            mouse_x,
            mouse_y,
            center_x,
            center_y,
            max_offset_x,
            max_offset_y,
        )
        iris_x = center_x + offset_x
        iris_y = center_y + offset_y
        pupil_rx = max(1, iris_rx // 2)
        pupil_ry = max(1, iris_ry // 2)

        for y in range(iris_y - iris_ry, iris_y + iris_ry + 1):
            for x in range(iris_x - iris_rx, iris_x + iris_rx + 1):
                if not (0 <= x < width and 0 <= y < height):
                    continue
                normalized_x = (x - iris_x) / iris_rx
                normalized_y = (y - iris_y) / iris_ry
                distance = normalized_x * normalized_x + normalized_y * normalized_y
                if distance > 1.0:
                    continue
                if inside_eye(x, y) and screen[y][x] in (" ", "."):
                    screen[y][x] = "1" if distance > 0.55 else "2"

        for y in range(iris_y - pupil_ry, iris_y + pupil_ry + 1):
            for x in range(iris_x - pupil_rx, iris_x + pupil_rx + 1):
                if not (0 <= x < width and 0 <= y < height):
                    continue
                normalized_x = (x - iris_x) / pupil_rx
                normalized_y = (y - iris_y) / pupil_ry
                if normalized_x * normalized_x + normalized_y * normalized_y > 1.0:
                    continue
                if inside_eye(x, y) and screen[y][x] in (" ", ".", "1", "2"):
                    screen[y][x] = "0"

        highlight_x = iris_x - 1
        highlight_y = iris_y - 1
        if (
            0 <= highlight_x < width
            and 0 <= highlight_y < height
            and inside_eye(highlight_x, highlight_y)
            and screen[highlight_y][highlight_x] in ("0", "1", "2")
        ):
            screen[highlight_y][highlight_x] = "'"

        for offset_x in lash_offsets:
            half_height = eye_half_height(offset_x)
            x = center_x + offset_x
            lash_y = center_y - half_height - 1
            if offset_x < 0:
                lash_x = x - 1
                lash_char = "/"
            elif offset_x > 0:
                lash_x = x + 1
                lash_char = "\\"
            else:
                lash_x = x
                lash_char = "'"
            if 0 <= lash_x < width and 0 <= lash_y < height - 1:
                screen[lash_y][lash_x] = lash_char

        for offset_x in (-(radius_x // 2), 0, radius_x // 2):
            half_height = eye_half_height(offset_x)
            x = center_x + offset_x
            lash_y = center_y + half_height + 1
            if 0 <= x < width and 0 <= lash_y < height - 1:
                screen[lash_y][x] = "'"

    status = f" {mouse_x:03d}:{mouse_y:03d} | 113 "
    status = status[:width]
    screen[-1][: len(status)] = status
    return ["".join(line).rstrip() for line in screen]


def colorize_line(line: str) -> str:
    return "".join(CELL_COLORS.get(char, char) for char in line)


def format_frame(lines: list[str]) -> str:
    frame: list[str] = []
    last_row = len(lines)
    for row, line in enumerate(lines, start=1):
        content = line if row == last_row else colorize_line(line)
        frame.append(f"\x1b[{row};1H{content}\x1b[K")
    return "".join(frame)


def main_posix() -> int:
    import select
    import termios
    import time
    import tty

    input_fd = sys.stdin.fileno()
    original_mode = termios.tcgetattr(input_fd)
    parser = InputParser()
    size = shutil.get_terminal_size()
    mouse_x = size.columns // 2
    mouse_y = size.lines // 2
    rendered: tuple[int, int, int, int, float] | None = None

    try:
        tty.setcbreak(input_fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?1006h\x1b[?1003h")
        sys.stdout.flush()

        started = time.monotonic()
        while True:
            size = shutil.get_terminal_size()
            blink = blink_amount(time.monotonic() - started)
            frame = (
                size.columns,
                size.lines,
                mouse_x,
                mouse_y,
                blink,
            )
            if frame != rendered:
                lines = render_eye(
                    size.columns,
                    size.lines,
                    mouse_x,
                    mouse_y,
                    blink,
                )
                sys.stdout.write(format_frame(lines))
                sys.stdout.flush()
                rendered = frame

            ready, _, _ = select.select([input_fd], [], [], 0.05)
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
    rendered: tuple[int, int, int, int, float] | None = None
    entered = False

    try:
        console.enable()
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()
        entered = True
        started = time.monotonic()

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

            frame = (
                snapshot[0],
                snapshot[1],
                snapshot[2],
                snapshot[3],
                blink_amount(time.monotonic() - started),
            )
            if frame != rendered:
                columns, rows, mouse_x, mouse_y, blink = frame
                lines = render_eye(columns, rows, mouse_x, mouse_y, blink)
                sys.stdout.write(format_frame(lines))
                sys.stdout.flush()
                rendered = frame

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
