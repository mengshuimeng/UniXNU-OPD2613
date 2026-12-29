"""PE smoke tests using generated headers; no bundled binaries."""
import struct
import unittest

from check import inspect_pe


def fixture():
    image = bytearray(528)
    image[:2] = b"MZ"
    struct.pack_into("<I", image, 60, 128)
    image[128:132] = b"PE\0\0"
    struct.pack_into("<HH", image, 132, 0xAA64, 1)
    struct.pack_into("<H", image, 148, 240)
    struct.pack_into("<H", image, 152, 0x20B)
    struct.pack_into("<I", image, 168, 0x1000)
    struct.pack_into("<H", image, 220, 10)
    struct.pack_into("<4I", image, 400, 16, 0x1000, 16, 512)
    struct.pack_into("<I", image, 428, 0x60000020)
    return image


class ImageChecks(unittest.TestCase):
    def test_accept_expected_headers(self):
        self.assertEqual(inspect_pe(fixture())["entry_rva"], "0x1000")

    def test_wrong_cpu_subsystem_or_entry(self):
        for offset, field, value in [(132, "H", 0x8664), (220, "H", 3),
                                     (168, "I", 0x1010), (428, "I", 0x40000000)]:
            with self.subTest(offset=offset):
                data = fixture()
                struct.pack_into("<" + field, data, offset, value)
                with self.assertRaises(ValueError):
                    inspect_pe(data)

    def test_reject_all_truncations(self):
        data = fixture()
        for size in range(len(data)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                inspect_pe(data[:size])
