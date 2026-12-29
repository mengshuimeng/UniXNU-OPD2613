"""Boot the local probe under AArch64 UEFI and validate the serial transcript."""
import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from check import BUILD, ROOT, inspect_pe


@dataclass(frozen=True)
class Guest:
    display: str | None
    cpus: int = 1
    ram_mib: int = 512
    dt_gic: int | None = None  # Force ArmVirt to publish a DTB instead of ACPI.

    @property
    def machine(self):
        return f"virt,acpi=off,gic-version={self.dt_gic}" if self.dt_gic else "virt,acpi=on"


CASES = {
    "ramfb": Guest("ramfb"),
    "blt": Guest("virtio-gpu-pci"),
    "none": Guest(None),
    "dt-v2": Guest("ramfb", 2, 512, 2),
    "dt-v3": Guest("ramfb", 4, 512, 3),
    "dt-large": Guest("ramfb", 4, 768, 3),
}
LOAD = "OPD2613-VM LoadImage=0x0"
BANNER = "OPD2613 UEFI probe / observation only"
RETURN = "OPD2613-VM StartImage="
UNSUPPORTED = "0x8000000000000003"
NOT_FOUND = "0x800000000000000e"


def require(value, message):
    if not value:
        raise ValueError(message)


def captures(pattern, line):
    match = re.fullmatch(pattern, line)
    require(match, f"unexpected serial line: {line!r}")
    return match.groups()


def map_pages(guest, line):
    entries, stride, pages = map(int, captures(
        r"map_entries=(\d+) stride=(\d+) conventional_pages=(\d+)", line))
    require(entries > 0 and stride >= 40 and stride % 8 == 0 and entries * stride <= 8 << 20,
            "unexpected EFI map dimensions")
    require(0 < pages <= guest.ram_mib * 256, "invalid conventional page count")
    return pages


def validate_matrix(traces):
    require(traces.keys() == CASES.keys(), "incomplete VM matrix")
    # Identical firmware, display, vCPUs and GIC. Allow 4 MiB variance in
    # firmware allocations while requiring the extra RAM to appear in the map.
    a, b = "dt-v3", "dt-large"
    delta = map_pages(CASES[b], traces[b][-3]) - map_pages(CASES[a], traces[a][-3])
    expected = (CASES[b].ram_mib - CASES[a].ram_mib) * 256
    require(abs(delta - expected) <= 1024, "EFI map did not track the RAM change")
    return delta


def validate(case, text, panel):
    """Accept exactly one complete invocation with matching guest and parent results."""
    lines = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text).splitlines()
    require(lines.count(LOAD) == 1 and lines.count(BANNER) == 1, "missing or repeated start")
    start = lines.index(LOAD)
    ends = [i for i, line in enumerate(lines) if line.startswith(RETURN)]
    require(len(ends) == 1 and ends[0] > start, "missing or repeated return")
    trace = lines[start:ends[0] + 1]
    guest = CASES[case]
    require(len(trace) >= 7 and trace[1] == BANNER, "incomplete or unexpected application")
    status = trace[-1][len(RETURN):]
    expected = {"ramfb": "0x0", "virtio-gpu-pci": UNSUPPORTED, None: NOT_FOUND}[guest.display]
    require(status == expected, f"{case}: expected {expected}, got {status}")
    if guest.dt_gic:
        require(trace[2:4] == [
            f"fdt=v17 cpus={guest.cpus} ram_bytes={guest.ram_mib << 20} psci=hvc gic=v{guest.dt_gic}",
            "dt_mt6878=false ufs_hc_match=unknown",
        ], "device tree does not describe this guest")
        gop = trace[4:-3]
    else:
        require(trace[2] == "fdt=absent", "unexpected DTB under ArmVirt ACPI")
        gop = trace[3:-3]
    map_pages(guest, trace[-3])
    coverage = "nonconventional" if guest.display == "ramfb" else "unavailable"
    require(trace[-2] == "framebuffer_coverage=" + coverage, "unexpected framebuffer coverage")
    if guest.display is None:
        require(gop == ["GOP unavailable: " + NOT_FOUND], "wrong GOP failure")
        return trace

    require(len(gop) == 3, "incomplete GOP output")
    w, h, pitch, fmt = map(int, captures(
        r"source=(?:console|first-available) mode=\d+ (\d+)x(\d+) pitch_px=(\d+) format=(\d+)",
        gop[0]))
    base, size, match = captures(r"base=(0x[0-9a-f]+) bytes=(\d+) android_match=(\w+)", gop[1])
    base, size = int(base, 16), int(size)
    expected_match = ("same" if [w, h] == panel else
                      "transposed" if [h, w] == panel else "different")
    require(w and h and match == expected_match, "resolution or Android comparison mismatch")
    if guest.display == "virtio-gpu-pci":
        require(fmt == 3 and base == size == 0, "expected PixelBltOnly without a linear framebuffer")
        require(gop[2] == "layout not confirmed: UnsupportedFormat", "unexpected BLT outcome")
    else:
        row, needed, end = captures(
            r"row_bytes=(\d+) required=(\d+) end_exclusive=(0x[0-9a-f]+)", gop[2])
        require(fmt in (0, 1) and pitch >= w and base > 0, "invalid direct mode")
        require(int(row) == pitch * 4 and int(needed) == pitch * 4 * h <= size,
                "framebuffer stride or capacity mismatch")
        require(int(end, 16) == base + size < 2**64, "framebuffer end mismatch")
    return trace


def environment(prefix):
    env = os.environ.copy()
    if prefix:
        usr = prefix.resolve() / "usr"
        lib = usr / "lib/x86_64-linux-gnu"
        env["LD_LIBRARY_PATH"] = f"{lib}:{usr.parent}/lib/x86_64-linux-gnu"
        env["QEMU_MODULE_DIR"] = str(lib / "qemu")
        command = [str(usr / "bin/qemu-system-aarch64"), "-L", str(usr / "share/qemu"),
                   "-L", str(usr / "share/seabios")]
    else:
        usr = Path("/usr")
        command = ["qemu-system-aarch64"]
    return command, env, usr / "share/qemu-efi-aarch64/QEMU_EFI.fd"


def boot(case, command, env, firmware, parent, timeout, output):
    # A fresh FAT directory and serial log per run: stale guest output cannot pass.
    with tempfile.TemporaryDirectory(prefix="opd2613-") as tmp:
        directory = Path(tmp)
        target = directory / "esp/EFI/BOOT/BOOTAA64.EFI"
        target.parent.mkdir(parents=True)
        target.write_bytes(parent)
        serial = directory / "serial.log"
        guest = CASES[case]
        args = command + [
            "-nodefaults", "-machine", guest.machine, "-cpu", "cortex-a57", "-accel", "tcg",
            "-smp", str(guest.cpus), "-m", f"{guest.ram_mib}M",
            "-display", "none", "-serial", "file:serial.log",
            "-qmp", "stdio", "-nic", "none", "-no-reboot", "-bios", str(firmware),
            "-drive", "file=fat:ro:esp,format=raw,if=none,id=esp,readonly=on",
            "-device", "virtio-blk-pci,drive=esp,bootindex=1",
        ]
        if guest.display:
            args += ["-device", guest.display]
        deadline = time.monotonic() + timeout
        with (output / f"{case}.stderr.log").open("wb") as errors, subprocess.Popen(
                args, cwd=directory, env=env, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=errors) as proc:
            try:
                while True:
                    if proc.poll() is not None:
                        raise RuntimeError(f"{case}: QEMU exited early; see {case}.stderr.log")
                    if serial.exists() and re.search(
                            rb"OPD2613-VM StartImage=0x[0-9a-f]+\r?\n", serial.read_bytes()):
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"{case}: no complete EFI return after {timeout}s")
                    time.sleep(0.1)
                # Quit the emulator via QMP. No guest shutdown/reset or physical device commands.
                proc.communicate(b'{"execute":"qmp_capabilities"}\n{"execute":"quit"}\n', timeout=5)
                require(proc.returncode == 0, f"QEMU exit {proc.returncode}")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                if serial.exists():
                    shutil.copyfile(serial, output / f"{case}.serial.log")
        return serial.read_text(encoding="ascii", errors="replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", type=Path, help="optional local Ubuntu amd64 package root")
    parser.add_argument("--firmware", type=Path, help="ArmVirt QEMU_EFI.fd override")
    parser.add_argument("--timeout", type=int, default=60, help="seconds per guest")
    args = parser.parse_args()
    output = BUILD / "vm"
    output.mkdir(parents=True, exist_ok=True)
    report = output / "report.json"
    report.unlink(missing_ok=True)
    command, env, default = environment(args.prefix)
    firmware = (args.firmware or default).resolve()
    child = (BUILD / "opd2613-gop.efi").read_bytes()
    parent = (BUILD / "vm-parent.efi").read_bytes()
    panel = json.loads((ROOT / "board/opd2613.json").read_text(encoding="utf-8"))["display_px"]
    results = {"probe": inspect_pe(child), "vm_parent": inspect_pe(parent),
               "firmware_sha256": hashlib.sha256(firmware.read_bytes()).hexdigest(),
               "qemu": subprocess.check_output([command[0], "--version"], env=env,
                                                text=True).splitlines()[0], "cases": {}}
    require(child in parent, "parent/probe mismatch; rebuild with check.py")
    results["configurations"] = {name: dict(asdict(g), machine=g.machine) for name, g in CASES.items()}
    for case in CASES:
        text = boot(case, command, env, firmware, parent, args.timeout, output)
        results["cases"][case] = validate(case, text, panel)
        print(f"PASS {case}: {results['cases'][case][-1]}", flush=True)
    results["conventional_page_delta"] = validate_matrix(results["cases"])
    report.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"Validated {len(CASES)} ARM64 guests; conventional page delta "
          f"{results['conventional_page_delta']}. See build/vm/report.json")


if __name__ == "__main__":
    main()
