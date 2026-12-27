import unittest

from termenal_eye import (
    BLINK_DURATION,
    BLINK_INTERVAL,
    InputParser,
    MouseEvent,
    blink_amount,
    format_frame,
    pupil_offset,
    render_eye,
)


def pupil_position(lines: list[str]) -> tuple[int, int]:
    for y, line in enumerate(lines[:-1]):
        x = line.find("0")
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


class BlinkAmountTests(unittest.TestCase):
    def test_eye_is_open_between_blinks(self) -> None:
        self.assertEqual(blink_amount(1.0), 0.0)
        self.assertEqual(blink_amount(BLINK_INTERVAL), 0.0)

    def test_blink_peaks_and_finishes(self) -> None:
        self.assertAlmostEqual(blink_amount(BLINK_DURATION / 2), 1.0)
        self.assertEqual(blink_amount(BLINK_DURATION), 0.0)
        self.assertAlmostEqual(
            blink_amount(BLINK_INTERVAL + BLINK_DURATION / 2),
            1.0,
        )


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

        self.assertIn("012:008", lines[-1])
        self.assertIn("113", lines[-1])

    def test_open_eye_contains_sclera_iris_pupil_and_highlight(self) -> None:
        text = "\n".join(render_eye(40, 12, 20, 6))

        self.assertIn(".", text)
        self.assertIn("1", text)
        self.assertIn("2", text)
        self.assertIn("0", text)
        self.assertIn("'", text)

    def test_closed_eye_hides_pupil(self) -> None:
        for blink in (0.95, 1.0):
            with self.subTest(blink=blink):
                lines = render_eye(40, 12, 20, 6, blink=blink)
                eye_text = "\n".join(lines[:-1])
                text = "\n".join(lines)

                self.assertNotIn("0", eye_text)
                self.assertIn("<", text)
                self.assertIn(">", text)
                self.assertGreaterEqual(text.count("'"), 10)

    def test_half_blink_is_between_open_and_closed(self) -> None:
        opened = render_eye(40, 12, 20, 6)
        half_closed = render_eye(40, 12, 20, 6, blink=0.5)
        closed = render_eye(40, 12, 20, 6, blink=1.0)

        self.assertNotEqual(half_closed, opened)
        self.assertNotEqual(half_closed, closed)

    def test_larger_terminal_produces_larger_eye(self) -> None:
        small = "\n".join(render_eye(40, 12, 20, 6))
        large = "\n".join(render_eye(60, 18, 30, 9))

        self.assertGreater(large.count("."), small.count("."))

    def test_open_eye_has_upper_and_lower_lashes(self) -> None:
        text = "\n".join(render_eye(40, 12, 20, 6))

        self.assertGreaterEqual(text.count("'"), 5)

    def test_small_terminal_shows_message(self) -> None:
        lines = render_eye(20, 4, 1, 1)

        self.assertIn("!!!", lines[2])

    def test_empty_terminal_has_no_lines(self) -> None:
        self.assertEqual(render_eye(0, 0, 1, 1), [])


class FormatFrameTests(unittest.TestCase):
    def test_frame_uses_absolute_positions(self) -> None:
        self.assertEqual(
            format_frame(["ab", "cd"]),
            "\x1b[1;1Hab\x1b[K\x1b[2;1Hcd\x1b[K",
        )

    def test_frame_colors_eye_parts(self) -> None:
        frame = format_frame([".120'", "012:008 | 113"])

        self.assertIn("\x1b[47m \x1b[0m", frame)
        self.assertIn("\x1b[44m \x1b[0m", frame)
        self.assertIn("\x1b[46m \x1b[0m", frame)
        self.assertIn("\x1b[40m \x1b[0m", frame)
        self.assertIn("\x1b[97m'\x1b[0m", frame)
        self.assertIn("\x1b[2;1H012:008 | 113\x1b[K", frame)


if __name__ == "__main__":
    unittest.main()
