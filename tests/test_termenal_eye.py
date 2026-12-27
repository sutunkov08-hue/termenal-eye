import unittest

from termenal_eye import (
    InputParser,
    MouseEvent,
    format_frame,
    pupil_offset,
    render_eye,
)


def pupil_position(lines: list[str]) -> tuple[int, int]:
    for y, line in enumerate(lines):
        x = line.find("@")
        if x >= 0:
            return x, y
    raise AssertionError("Pupil not found")


class InputParserTests(unittest.TestCase):
    def test_parses_sgr_mouse_events(self) -> None:
        parser = InputParser()
        events, quit_requested = parser.feed(
            b"\x1b[<0;10;20M\x1b[<35;30;40M\x1b[<0;10;20m"
        )

        self.assertEqual(
            events,
            [
                MouseEvent(x=10, y=20, button=0, release=False),
                MouseEvent(x=30, y=40, button=35, release=False),
                MouseEvent(x=10, y=20, button=0, release=True),
            ],
        )
        self.assertFalse(quit_requested)

    def test_handles_split_escape_sequence(self) -> None:
        parser = InputParser()

        self.assertEqual(parser.feed(b"\x1b[<35;1"), ([], False))
        events, quit_requested = parser.feed(b"2;3M")

        self.assertEqual(
            events,
            [MouseEvent(x=12, y=3, button=35, release=False)],
        )
        self.assertFalse(quit_requested)

    def test_ignores_other_input_and_detects_quit(self) -> None:
        parser = InputParser()

        events, quit_requested = parser.feed(b"abc\x1b[Aq")

        self.assertEqual(events, [])
        self.assertTrue(quit_requested)

    def test_returns_events_before_quit(self) -> None:
        parser = InputParser()

        events, quit_requested = parser.feed(b"\x1b[<35;4;5Mq")

        self.assertEqual(
            events,
            [MouseEvent(x=4, y=5, button=35, release=False)],
        )
        self.assertTrue(quit_requested)


class PupilOffsetTests(unittest.TestCase):
    def test_centered_mouse_produces_centered_pupil(self) -> None:
        self.assertEqual(pupil_offset(20, 6, 20, 6, 5, 2), (0, 0))

    def test_offset_is_clamped_to_eye(self) -> None:
        self.assertEqual(pupil_offset(100, 100, 20, 6, 5, 2), (5, 2))
        self.assertEqual(pupil_offset(-100, -100, 20, 6, 5, 2), (-5, -2))


class RenderEyeTests(unittest.TestCase):
    def test_pupil_follows_mouse_horizontally(self) -> None:
        left = render_eye(40, 12, 1, 6)
        right = render_eye(40, 12, 39, 6)

        self.assertLess(pupil_position(left)[0], pupil_position(right)[0])

    def test_pupil_follows_mouse_vertically(self) -> None:
        top = render_eye(40, 12, 20, 1)
        bottom = render_eye(40, 12, 20, 11)

        self.assertLess(pupil_position(top)[1], pupil_position(bottom)[1])

    def test_status_contains_mouse_position(self) -> None:
        lines = render_eye(40, 12, 12, 8)

        self.assertIn("mouse: 12,8", lines[-1])

    def test_small_terminal_shows_message(self) -> None:
        lines = render_eye(20, 4, 1, 1)

        self.assertIn("Terminal too small", lines[2])

    def test_empty_terminal_has_no_lines(self) -> None:
        self.assertEqual(render_eye(0, 0, 1, 1), [])


class FormatFrameTests(unittest.TestCase):
    def test_frame_uses_absolute_positions(self) -> None:
        self.assertEqual(
            format_frame(["ab", "cd"]),
            "\x1b[1;1Hab\x1b[K\x1b[2;1Hcd\x1b[K",
        )


if __name__ == "__main__":
    unittest.main()
