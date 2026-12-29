"""Synthetic transcripts verify the runner itself, not the firmware."""
import unittest

from vm.run import BANNER, CASES, LOAD, NOT_FOUND, RETURN, UNSUPPORTED, validate, validate_matrix


PANEL = [1980, 2800]
MAP = "map_entries=29 stride=48 conventional_pages=120000"
NO_FB = "framebuffer_coverage=unavailable"
LINEAR = [
    LOAD, BANNER, "fdt=absent",
    "source=console mode=7 3x2 pitch_px=4 format=1",
    "base=0x1000 bytes=48 android_match=different",
    "row_bytes=16 required=32 end_exclusive=0x1030",
    MAP, "framebuffer_coverage=nonconventional", RETURN + "0x0",
]
DT = [LOAD, BANNER, "fdt=v17 cpus=4 ram_bytes=536870912 psci=hvc gic=v3",
      "dt_mt6878=false ufs_hc_match=unknown", *LINEAR[3:]]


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
        text = serial([LOAD, BANNER, "fdt=absent", "GOP unavailable: " + NOT_FOUND,
                       MAP, NO_FB, RETURN + NOT_FOUND])
        validate("none", text, PANEL)
        with self.assertRaises(ValueError):
            validate("none", text.replace(RETURN + NOT_FOUND, RETURN + "0x0"), PANEL)
        with self.assertRaises(ValueError):
            validate("none", text.replace(NOT_FOUND, UNSUPPORTED, 1), PANEL)

    def test_blt_only_is_not_a_linear_framebuffer(self):
        text = serial([
            LOAD, BANNER, "fdt=absent", "source=console mode=1 640x480 pitch_px=640 format=3",
            "base=0x0 bytes=0 android_match=different",
            "layout not confirmed: UnsupportedFormat", MAP, NO_FB, RETURN + UNSUPPORTED,
        ])
        validate("blt", text, PANEL)
        with self.assertRaises(ValueError):
            validate("blt", text.replace("bytes=0", "bytes=1"), PANEL)
        with self.assertRaises(ValueError):
            validate("ramfb", text, PANEL)

    def test_device_tree_tracks_the_guest_not_the_android_profile(self):
        text = serial(DT)
        validate("dt-v3", text, PANEL)
        for old, new in (("cpus=4", "cpus=8"), ("536870912", "805306368"),
                         ("hvc", "smc"), ("v3", "v2"), ("false", "true"),
                         ("unknown", "same")):
            with self.subTest(field=old), self.assertRaises(ValueError):
                validate("dt-v3", text.replace(old, new), PANEL)
        for wrong in ("dt-v2", "dt-large", "ramfb"):
            with self.assertRaises(ValueError):
                validate(wrong, text, PANEL)

    def test_require_consistent_map_and_full_coverage(self):
        for old, new in ((MAP, ""), ("stride=48", "stride=32"), ("entries=29", "entries=0"),
                         ("120000", "131073"), ("nonconventional", "partial")):
            with self.subTest(field=old), self.assertRaises(ValueError):
                validate("ramfb", serial(LINEAR).replace(old, new), PANEL)

    def test_map_must_grow_independently_of_tree(self):
        traces = dict.fromkeys(CASES, DT)
        large = serial(DT).replace("536870912", "805306368")
        traces["dt-large"] = validate("dt-large", large, PANEL)
        with self.assertRaises(ValueError):
            validate_matrix(traces)
        traces["dt-large"] = validate("dt-large", large.replace("120000", "185536"), PANEL)
        self.assertEqual(validate_matrix(traces), 65536)
        del traces["none"]
        with self.assertRaises(ValueError):
            validate_matrix(traces)
