"""Tests for host checks, not substitutes for actually running the encoder."""

import unittest

if __package__:
    from . import csf
else:
    import csf


GRID = """RUN_COMPUTE.x_axis.srt0
Binary: 0x105000000
Address: 0x107000000
Shader 0x1234abc (GPU VA 105000000) sz 12288
Workgroup size X: 8
Workgroup size Y: 1
Workgroup size Z: 1
Job size X: 4
Job size Y: 1
Job size Z: 1
"""

DRAW = """RUN_IDVS.varying_srt0
Draw mode: Triangles
Index count: 3
Binary: 0x105001000
Binary: 0x105002000
FB Width: 64
FB Height: 64
RUN_FRAGMENT.tile_order=zorder
"""


class CsfChecks(unittest.TestCase):
    def test_grid_difference(self):
        first = bytes([0, 4, 0])
        self.assertEqual(csf.check_grid(first, bytes([0, 8, 0])), 1)
        for second in (first, bytes([0, 5, 0]), bytes([0, 8]), bytes([0, 8, 1])):
            with self.subTest(second=second), self.assertRaises(ValueError):
                csf.check_grid(first, second)

    def test_grid_size_and_local_size_are_distinct(self):
        with self.assertRaises(ValueError):
            csf.validate_decode("grid8", GRID)
        with self.assertRaises(ValueError):
            csf.validate_decode("grid4", GRID.replace("Workgroup size X: 8", "Workgroup size X: 4"))

    def test_normalization_keeps_simulated_addresses(self):
        cleaned = csf.validate_decode("grid4", GRID)
        self.assertEqual(cleaned, GRID.replace("0x1234abc", "<host>"))
        with self.assertRaises(ValueError):
            csf.validate_decode("grid4", GRID.replace("0x105000000", "0x105000001"))

    def test_render_stages(self):
        self.assertEqual(csf.validate_decode("draw", DRAW), DRAW)
        for sample in (DRAW.replace("RUN_IDVS", "NOOP"), DRAW + "RUN_FRAGMENT\n",
                       DRAW.replace("0x105002000", "0x105001000"),
                       DRAW.replace("FB Width: 64", "FB Width: 640")):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                csf.validate_decode("draw", sample)


if __name__ == "__main__":
    unittest.main()
