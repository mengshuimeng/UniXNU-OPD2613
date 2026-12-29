"""Run host tests, cross-compile the read-only probe, and verify its PE target."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"


def inspect_pe(data):
    if data[:2] != b"MZ" or len(data) < 64:
        raise ValueError("missing DOS header")
    pe = struct.unpack_from("<I", data, 60)[0]
    if data[pe:pe + 4] != b"PE\0\0" or len(data) < pe + 24 + 70:
        raise ValueError("not a PE executable")
    opt = pe + 24
    machine, count = struct.unpack_from("<HH", data, pe + 4)
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    magic = struct.unpack_from("<H", data, opt)[0]
    entry = struct.unpack_from("<I", data, opt + 16)[0]
    subsystem = struct.unpack_from("<H", data, opt + 68)[0]
    if (machine, magic, subsystem) != (0xAA64, 0x20B, 10):
        raise ValueError("expected ARM64 PE32+ EFI application")
    sections = opt + opt_size
    if opt_size < 70 or not count or sections + 40 * count > len(data):
        raise ValueError("invalid section table")
    executable = False
    for i in range(count):
        pos = sections + i * 40
        size, start, raw_size, offset = struct.unpack_from("<4I", data, pos + 8)
        flags = struct.unpack_from("<I", data, pos + 36)[0]
        if raw_size and offset + raw_size > len(data):
            raise ValueError("truncated PE section")
        if flags & 0x20000000 and start <= entry < start + min(size, raw_size):
            executable = True
    if not entry or not executable:
        raise ValueError("no file-backed executable entry point")
    return {"machine": "ARM64", "subsystem": "EFI_APPLICATION", "entry_rva": hex(entry),
            "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", help="path to Zig 0.13.0")
    opts = parser.parse_args()
    local = ROOT / ".tools" / "ziglang" / ("zig.exe" if os.name == "nt" else "zig")
    zig = opts.zig or (str(local) if local.is_file() else shutil.which("zig"))
    if not zig or subprocess.check_output([zig, "version"], text=True).strip() != "0.13.0":
        parser.error("Zig 0.13.0 required; see README.md")
    BUILD.mkdir(exist_ok=True)
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(BUILD / "zig-cache"),
               ZIG_LOCAL_CACHE_DIR=str(BUILD / "local-cache"))

    def run(*cmd):
        subprocess.run(cmd, cwd=ROOT, env=env, check=True)

    run(sys.executable, "-B", "-m", "unittest", "discover", "-v")
    run(zig, "fmt", "--check", "probe", "vm/harness.zig")
    profile = json.loads((ROOT / "board/opd2613.json").read_text(encoding="utf-8"))
    w, h = profile["display_px"]
    if profile["model"] != "OPD2613" or not all(type(v) is int and 0 < v < 65536 for v in (w, h)):
        raise ValueError("invalid OPD2613 display profile")
    ufs = int(profile["ufs_hc_base"], 16)
    if not 0 < ufs < 2**64 or ufs % 4096:
        raise ValueError("invalid OPD2613 UFS host reference")
    (BUILD / "profile.zig").write_text(
        f"pub const width: u32 = {w};\npub const height: u32 = {h};\n"
        f"pub const ufs_base: u64 = {ufs:#x};\n", encoding="ascii")
    run(zig, "test", "--dep", "profile", "-Mroot=probe/mock.zig", "-Mprofile=build/profile.zig")
    image = BUILD / "opd2613-gop.efi"
    run(zig, "build-exe", "-target", "aarch64-uefi", "-O", "ReleaseSmall",
        "--dep", "profile", "-Mroot=probe/main.zig", "-Mprofile=build/profile.zig",
        "-femit-bin=build/opd2613-gop.efi")
    child = image.read_bytes()
    report = {"probe": inspect_pe(child)}
    run(zig, "build-exe", "-target", "aarch64-uefi", "-O", "ReleaseSmall",
        "--dep", "probe_efi", "-Mroot=vm/harness.zig", "-Mprobe_efi=build/opd2613-gop.efi",
        "-femit-bin=build/vm-parent.efi")
    parent = (BUILD / "vm-parent.efi").read_bytes()
    report["vm_parent"] = inspect_pe(parent)
    if child not in parent:
        raise ValueError("VM harness is not carrying the freshly built probe")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
