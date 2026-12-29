"""Compare Android observations with the malachite reference source, offline."""

import argparse
import json
from pathlib import Path
import re


PROFILE = Path(__file__).with_name("opd2613.json")
PKG = Path("Platforms/Xiaomi/malachitePkg")
DSC = PKG / "malachite.dsc"
UFS = PKG / "Drivers/UfsMtkDxe/UfsMtkDxe.h"
MAP = PKG / "Library/MemoryMapLib/MemoryMapLib.c"


def one(text, pattern, name):
    hits = re.findall(pattern, text, re.MULTILINE)
    if len(hits) != 1:
        raise ValueError(f"{name}: expected 1 definition, found {len(hits)}")
    return hits[0]


def read_c(path):
    # Match only declarations, never addresses in explanatory comments.
    return re.sub(r"/\*.*?\*/|//[^\n]*", " ", path.read_text(encoding="utf-8-sig"),
                  flags=re.DOTALL)


def reference(root):
    dsc = (root / DSC).read_text(encoding="utf-8-sig")
    header, mmap = read_c(root / UFS), read_c(root / MAP)

    def pcd(suffix):
        key = "PcdFrameBuffer" + suffix
        value = one(dsc, rf"^[ \t]*\w+\.{key}\s*\|\s*(\d+)[ \t]*(?:#.*)?$", key)
        if int(value) <= 0:
            raise ValueError(f"non-positive {key}")
        return int(value)

    def region(label):
        pattern = rf'^\s*\{{\s*"{label}"\s*,\s*(0[xX][0-9a-fA-F]+)\s*,'
        return hex(int(one(mmap, pattern, label), 16))

    def ufs_base(block):
        name = f"UFS_MTK_{block}_BASE"
        pattern = rf"^\s*#\s*define\s+{name}\s+(0[xX][0-9a-fA-F]+)[ULul]*[ \t]*$"
        address = hex(int(one(header, pattern, name), 16))
        if address != region("UFS " + block):
            raise ValueError(f"{name}: driver and memory map disagree")
        return address

    width, height, stride = pcd("Width"), pcd("Height"), pcd("Stride")
    if stride < width:
        raise ValueError("reference stride is narrower than its width")
    family = one(dsc, r"^\s*!include\s+(MT\d+)Pkg/", "MediaTek package")
    return {
        "platform": family.lower(),
        "display_px": [width, height],
        "ufs_hc_base": ufs_base("HC"),
        "ufs_phy_base": ufs_base("PHY"),
        "framebuffer_stride_px": stride,
        "framebuffer_base": region("Display Reserved"),
        "framebuffer_color_bits": pcd("ColorDepth"),
        "gic_dist_base": region("GIC Distributor"),
        "gic_redist_base": region("GIC Redistributors"),
    }


def compare(profile, ref):
    rows = {}
    for key, expected in ref.items():
        actual = profile[key]
        if actual is None:
            status = "unknown"
        else:
            status = "match" if expected == actual else "different"
        rows[key] = {"target": actual, "reference": expected, "status": status}
    # A physical panel size does not establish the early framebuffer mode.
    # This tests only the hypothesis of unscaled, native resolution scanout.
    return {
        "model": profile["model"], "soc": profile["soc"], "fields": rows,
        "reference_stride_too_small_for_native_width":
            ref["framebuffer_stride_px"] < profile["display_px"][0],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path, help="root of uefi-malachite, branch malachite")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        result = compare(json.loads(PROFILE.read_text(encoding="utf-8")),
                         reference(args.reference))
    except (OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{result['model']} / {result['soc']} vs malachite: observations, not boot approval")
        for key, row in result["fields"].items():
            print(f"{row['status']:9} {key:24} target={row['target']} reference={row['reference']}")
        if result["reference_stride_too_small_for_native_width"]:
            print("Reference stride is too small for unscaled native panel width.")


if __name__ == "__main__":
    main()
