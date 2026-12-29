"""Synthetic transcripts verify the runner itself, not the firmware."""
import unittest

from vm.run import BANNER, LOAD, NOT_FOUND, RETURN, UNSUPPORTED, validate


PANEL = [1980, 2800]
LINEAR = [
    LOAD, BANNER,
    "source=console mode=7 3x2 pitch_px=4 format=1",
    "base=0x1000 bytes=48 android_match=different",
    "row_bytes=16 required=32 end_exclusive=0x1030",
    RETURN + "0x0",
]


def serial(lines):
    return "\033[2Jfirmware\r\n" + "\r\n".join(lines) + "\r\n"


class GuestChecks(unittest.TestCase):
    def test_accept_padded_linear(self):
        self.assertEqual(validate("ramfb", serial(LINEAR), PANEL), LINEAR)

    def test_missing_or_duplicate_return_never_passes(self):
        for lines in (LINEAR[:-1], LINEAR + LINEAR, LINEAR[1:], LINEAR + [RETURN + "0x0"]):
            with self.assertRaises(ValueError):
                validate("ramfb", serial(lines), PANEL)

    def test_recalculate_layout_and_compare_orientation(self):
        for old, new in (("pitch_px=4", "pitch_px=2"), ("required=32", "required=24"),
                         ("bytes=48", "bytes=31"), ("0x1030", "0x1020"),
                         ("different", "same"), ("format=1", "format=3")):
            with self.subTest(field=old), self.assertRaises(ValueError):
                validate("ramfb", serial(LINEAR).replace(old, new), PANEL)

    def test_missing_protocol_needs_both_statuses(self):
        text = serial([LOAD, BANNER, "GOP unavailable: " + NOT_FOUND, RETURN + NOT_FOUND])
        validate("none", text, PANEL)
        with self.assertRaises(ValueError):
            validate("none", text.replace(RETURN + NOT_FOUND, RETURN + "0x0"), PANEL)
        with self.assertRaises(ValueError):
            validate("none", text.replace(NOT_FOUND, UNSUPPORTED, 1), PANEL)

    def test_blt_only_is_not_a_linear_framebuffer(self):
        text = serial([
            LOAD, BANNER, "source=console mode=1 640x480 pitch_px=640 format=3",
            "base=0x0 bytes=0 android_match=different",
            "layout not confirmed: UnsupportedFormat", RETURN + UNSUPPORTED,
        ])
        validate("blt", text, PANEL)
        with self.assertRaises(ValueError):
            validate("blt", text.replace("bytes=0", "bytes=1"), PANEL)
        with self.assertRaises(ValueError):
            validate("ramfb", text, PANEL)
