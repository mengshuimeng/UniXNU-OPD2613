"""Build the offline NativeMali CSF v11 encoder and Mesa decoder on Linux."""

import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import zipfile

if __package__:
    from . import valhall
else:
    import valhall

# Only the model, descriptor formats and decoder dispatch need v11 support.
# Leave the compiler, Darwin-specific code, kmod and Vulkan untouched.
PAN_FILES = (
    "genxml/decode.h", "genxml/decode_common.c", "genxml/gen_macros.h",
    "genxml/meson.build", "lib/meson.build", "lib/pan_format.h",
    "lib/pan_mod.h", "model/pan_model.c",
)
ARCHES = (4, 5, 6, 7, 9, 10, 11, 12, 13, 14)
CSF_SOURCES = ("descriptors_mali_v11", "csf_mali_v11_shaders", "csf_mali_v11")
PROGRAMS = ("csf_subset", "csf_smoke", "csf_fixture.bc", "valhall_smoke")


def prepare(archives, work):
    valhall.extract(archives, work)
    mesa = work / "mesa"
    driver = valhall.PREFIX.removesuffix("air-to-valhall/")
    darwin = driver.split("drivers/")[0] + "panvk-darwin/"
    with zipfile.ZipFile(work / valhall.NATIVE) as z:
        for name in z.namelist():
            for folder, target in (("csf-mali-v11/", "csf"), ("schema/include/", "schema")):
                if name.startswith(driver + folder) and name.endswith((".h", ".c", ".cpp")):
                    path = work / target / name.removeprefix(driver + folder)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(z.read(name))
        xml = mesa / "src/panfrost/genxml/v11.xml"
        xml.write_bytes(z.read(darwin + "v11.xml"))
        patch = z.read(darwin + "mesa-panvk-darwin.patch")
    args = ["git", "apply", *["--include=src/panfrost/" + p for p in PAN_FILES]]
    subprocess.run(args, cwd=mesa, input=patch, check=True)


def build_deps(work, jobs):
    build = valhall.build_mesa(work, jobs)
    targets = ["genxml/libpanfrost_decode.a", "lib/libpan-arch-v11.a",
               "lib/libpan-format-v11.a"]
    targets += [f"genxml/libpandecode-arch-v{v}.a" for v in ARCHES]
    subprocess.run(["ninja", "-C", "b", "-j", str(jobs),
                    *["src/panfrost/" + target for target in targets]],
                   cwd=work, check=True)
    valhall.compile_tests(work, build, jobs)
    return build


def subset_source(source):
    """Leave every self-contained upstream test intact, including assertions."""
    lines = source.splitlines(keepends=True)
    # One-based ranges refer to the hash-checked 722aff5 archive only.
    for number, start, end, fixture in (
        (4, 419, 615, "runtime_examples.air"),
        (2, 299, 361, "scanout_convert.air"),
    ):
        section = "".join(lines[start-1:end])
        if (f"TEST {number}:" not in lines[start-1] or fixture not in section
                or section.count("[PASS] Test ") != 1
                or not section.rstrip().endswith("}")):
            raise ValueError(f"unexpected upstream test {number} boundaries")
        lines[start-1:end] = [f'    puts("[SKIP] Test {number}: missing {fixture}");\n']
    body = "".join(lines)
    if "/Users/" in body or body.count("[PASS] Test ") != 12:
        raise ValueError("unexpected external fixtures or test count")
    return body.replace("ALL CSF MALI V11 + PANDECODE TESTS PASSED!",
                        "Finished offline subset (2 and 4 skipped)").replace(
        "Context init compiled 7 built-in", "Context init compiled built-in")


def compile_encoder(work, build):
    print("Building the three NativeMali CSF v11 sources ...", flush=True)
    common = valhall.flags(build)
    common += ["-DPAN_ARCH=11", "-I.", "-Icsf/include", "-Icsf/src",
               "-Ischema", "-Ib/src/panfrost"]
    common += shlex.split(subprocess.check_output(
        ["pkg-config", "--cflags", "libdrm"], text=True))
    cflags = [arg for arg in common if not arg.startswith("-std=")]
    cc = shlex.split(os.environ.get("NATIVE_CC", "clang-14"))
    for name in CSF_SOURCES:
        subprocess.run([*cc, "-std=gnu11", *cflags, "-c", f"csf/src/{name}.c",
                        "-o", name + ".o"], cwd=work, check=True)
    test = work / "csf/tests/test_csf_mali_v11.cpp"
    (work / "csf_subset.cpp").write_text(subset_source(test.read_text()))
    shutil.copyfile(valhall.HERE / "csf_fixture.ll", work / "csf_fixture.ll")
    subprocess.run([*cc, "-Wno-override-module", "-x", "ir", "-emit-llvm", "-c",
                    "csf_fixture.ll", "-o", "csf_fixture.bc"], cwd=work, check=True)
    link_probe(work, build, common, Path("csf_subset.cpp"))
    link_probe(work, build, common, valhall.HERE / "csf_smoke.cpp")


def link_probe(work, build, common, source):
    cxx = shlex.split(os.environ.get("NATIVE_CXX", "clang++-14"))
    # The upstream test invokes the encoder inside assert(). Never use NDEBUG.
    objects = [name + ".o" for name in (*valhall.SOURCES, *CSF_SOURCES)]
    libs = sorted((build / "src").rglob("lib*.a"))
    subprocess.run([*cxx, *common, "-UNDEBUG", source, *objects,
                    "-Wl,--start-group", *libs, "-Wl,--end-group",
                    "-lz", "-lzstd", "-ldl", "-lm", "-pthread", "-ldrm", "-lexpat",
                    "-o", source.stem], cwd=work, check=True)


def run_subset(work):
    proc = subprocess.run([work / "csf_subset"], cwd=work, stdout=subprocess.PIPE,
                          text=True)
    print(proc.stdout, end="", flush=True)
    proc.check_returncode()
    passed = re.findall(r"^\[PASS\] Test (\d+):", proc.stdout, re.M)
    skipped = re.findall(r"^\[SKIP\] Test (\d+):", proc.stdout, re.M)
    if passed != [str(i) for i in range(1, 15) if i not in (2, 4)] or skipped != ["2", "4"]:
        raise SystemExit("unexpected upstream test coverage")


def validate_decode(name, text):
    """Confirm the decoded jobs actually refer to this test's shader buffers."""
    if name == "draw":
        expected = ["RUN_IDVS", "RUN_FRAGMENT", "Draw mode: Triangles", "Index count: 3",
                    "Binary: 0x105001000", "Binary: 0x105002000", "FB Width: 64", "FB Height: 64"]
    else:
        expected = ["RUN_COMPUTE", "Binary: 0x105000000", "Address: 0x107000000",
                    "Workgroup size X: 8", "Workgroup size Y: 1", "Workgroup size Z: 1",
                    f"Job size X: {name.removeprefix('grid')}", "Job size Y: 1", "Job size Z: 1"]
    lines = {s.strip() for s in text.splitlines()}
    for marker in expected:
        if marker.startswith("RUN_"):
            if len(re.findall(r"\b" + marker + r"\b", text)) != 1:
                raise ValueError(f"{name}: expected one {marker}")
        elif marker not in lines:
            raise ValueError(f"{name}: missing {marker}")
    # Mesa logs a host pointer beside each simulated GPU address. Only the
    # pointer varies with ASLR; retain the simulated address and all other data.
    return re.sub(r"(?m)^Shader 0x[0-9a-f]+ (?=\(GPU VA )", "Shader <host> ", text)


def check_grid(a, b):
    changed = [i for i, values in enumerate(zip(a, b)) if values[0] != values[1]]
    if len(a) != len(b) or len(changed) != 1 or (a[changed[0]], b[changed[0]]) != (4, 8):
        raise ValueError("expected exactly one 4 -> 8 byte in the two root streams")
    return changed[0]


def exercise(programs, work):
    run_subset(programs)
    subprocess.run([programs / "valhall_smoke", work / "standalone"], cwd=work, check=True)
    results = work / "first"
    paths = []
    for name in ("host_compute", "host_vertex", "fragment_main"):
        paths += [name + ".bin", name + ".disasm"]
    for name in ("grid4", "grid8", "draw"):
        paths += [name + ".csf", name + ".slab", name + ".txt"]
    for output in (results, work / "second"):
        subprocess.run([programs / "csf_smoke", programs / "csf_fixture.bc", output],
                       cwd=work, check=True)
        for name in ("grid4", "grid8", "draw"):
            path = output / (name + ".txt")
            path.write_text(validate_decode(name, path.read_text()))
    for path in paths:
        first = results / path
        if not first.stat().st_size or first.read_bytes() != (work / "second" / path).read_bytes():
            raise ValueError(f"empty or unstable output: {path}")
    offset = check_grid((results / "grid4.csf").read_bytes(),
                        (results / "grid8.csf").read_bytes())
    print(f"PASS grid change: byte offset {offset}, 4 -> 8")
    print("PASS: 15 artifacts matched across processes (host pointers normalized in text)")
    print("standalone fragment:", valhall.sha256(work / "standalone/shader.bin"))
    for path in paths:
        if path.endswith((".csf", ".slab", ".bin")):
            print(valhall.sha256(results / path), path)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path,
                        default=valhall.ROOT.parent / "Air6-Upstreams/NativeMali")
    parser.add_argument("--out", type=Path, default=valhall.ROOT / "build/gpu/csf")
    parser.add_argument("-j", "--jobs", type=int, default=4)
    parser.add_argument("--replay", action="store_true",
                        help="rerun trusted local executables in --out; compare to saved results")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("jobs must be positive")
    out = args.out.resolve()
    with tempfile.TemporaryDirectory(prefix="native-csf-") as tmp:
        work = Path(tmp).resolve()
        if args.replay:
            results = exercise(out, work)
            for path in sorted(results.iterdir()):
                if path.read_bytes() != (out / path.name).read_bytes():
                    raise ValueError(f"replay differs from {path.name}")
            print("PASS: replay matches the saved CSF artifacts")
        else:
            prepare(args.archives, work)
            build = build_deps(work, args.jobs)
            compile_encoder(work, build)
            results = exercise(work, work)
            out.mkdir(parents=True, exist_ok=True)
            for path in [*(work / p for p in PROGRAMS), *results.iterdir()]:
                shutil.copy2(path, out / path.name)
            print("PASS: offline CSF encoding and pandecode, no hardware execution")


if __name__ == "__main__":
    main()
