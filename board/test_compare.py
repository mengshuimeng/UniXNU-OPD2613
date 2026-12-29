"""Synthetic inputs keep the tests independent of external checkouts."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from board.compare import DSC, MAP, PROFILE, UFS, compare, reference


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = json.loads(PROFILE.read_text(encoding="utf-8"))
        self.put(DSC, "!include MT6878Pkg/fake.inc\n" + "".join(
            f"T.PcdFrameBuffer{field}|{value}\n"
            for field, value in [("Width", 640), ("Height", 480),
                                 ("Stride", 672), ("ColorDepth", 24)]
        ))
        self.put(UFS, "/*\n#define UFS_MTK_HC_BASE 0xffff\n*/\n"
                 "#define UFS_MTK_HC_BASE 0x112B0000ull // synthetic\n"
                 "#define UFS_MTK_PHY_BASE 0x0500UL\n")
        self.put(MAP, "".join(
            f'  {{"{label}", {address}, 0, 0}},\n'
            for label, address in [("UFS HC", "0x112b0000"), ("UFS PHY", "0x500"),
                                   ("Display Reserved", "0x600"),
                                   ("GIC Distributor", "0x700"),
                                   ("GIC Redistributors", "0x800")]
        ))

    def put(self, path, data):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(data, encoding="utf-8")

    def test_keeps_missing_measurements_unknown(self):
        result = compare(self.profile, reference(self.root))
        rows = result["fields"]
        self.assertEqual(rows["ufs_hc_base"]["status"], "match")
        self.assertEqual(rows["ufs_phy_base"]["status"], "unknown")
        self.assertIsNone(rows["ufs_phy_base"]["target"])
        self.assertEqual(rows["display_px"]["status"], "different")
        self.assertTrue(result["reference_stride_too_small_for_native_width"])

    def test_changed_reference_is_detected(self):
        for path, old in [(UFS, "0x112B0000"), (MAP, "0x112b0000")]:
            self.put(path, (self.root / path).read_text().replace(old, "0x400"))
        result = compare(self.profile, reference(self.root))
        self.assertEqual(result["fields"]["ufs_hc_base"]["status"], "different")

    def test_inconsistent_ufs(self):
        self.put(MAP, (self.root / MAP).read_text().replace("0x500", "0xabc"))
        with self.assertRaisesRegex(ValueError, "disagree"):
            reference(self.root)

    def test_duplicate_definition(self):
        self.put(DSC, (self.root / DSC).read_text() + "T.PcdFrameBufferWidth|888\n")
        with self.assertRaisesRegex(ValueError, "found 2"):
            reference(self.root)

    def test_invalid_stride(self):
        self.put(DSC, (self.root / DSC).read_text().replace("|672", "|639"))
        with self.assertRaisesRegex(ValueError, "narrower"):
            reference(self.root)
