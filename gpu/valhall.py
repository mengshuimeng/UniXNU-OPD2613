"""Build and exercise NativeMali with a pinned Mesa on a Linux host (no device)."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NATIVE = "NativeMali-722aff5.zip"
MESA = "mesa-85fda3b36405.tar.gz"
HASHES = {
    NATIVE: "fd8c2aabb206f194e01b8f83adb63d8d4ab30119d41535cb2cec317f6efcbb0e",
    MESA: "4c50258715636fb7aeb7a67d07cff23a33bc0d85f7a4c57f9bd48c6db4e448ff",
}
PREFIX = ("xiaoxin-pad-pro-12.7-2025-ipados27-722aff584fc8e75fd984715a9f695c3e1fa0501e/"
          "nativemali/drivers/ipados27-nativemali/air-to-valhall/")
# In this revision, -Dtools=panfrost alone can produce a libnir with just
# nir_stub.c.o. Enable a GL configuration but build no GL renderer.
OPTIONS = """
    --buildtype=release --wrap-mode=nofallback -Doptimization=1
    -Dgallium-drivers=softpipe -Dvulkan-drivers= -Dplatforms= -Dtools=panfrost
    -Dopengl=true -Dglx=disabled -Degl=disabled -Dgbm=disabled -Dllvm=disabled
    -Dpanfrost-rust=false -Dvideo-codecs= -Dbuild-tests=false
""".split()
SOURCES = ("bitcode_reader", "mtlb_parser", "air_metadata", "air_to_nir",
           "valhall_pipeline", "air_to_nir_cabi", "air_cache")
TESTS = ("valhall_smoke", "valhall_regress")


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def extract(archives, work):
    for name, digest in HASHES.items():
        # Only unpack the exact archives, into an empty temporary directory.
        src = work / name
        shutil.copyfile(archives / name, src)
        if sha256(src) != digest:
            raise SystemExit(f"SHA-256 mismatch: {name}")
        print(f"Verified {name}: {digest}", flush=True)
    with zipfile.ZipFile(work / NATIVE) as z:
        for name in z.namelist():
            if name.startswith(PREFIX) and name.endswith((".h", ".hpp", ".cpp")):
                dest = work / "air" / name.removeprefix(PREFIX)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(name))
    (work / "mesa").mkdir()
    subprocess.run(["tar", "-xzf", MESA, "-C", "mesa", "--strip-components=1"],
                   cwd=work, check=True)


def build_mesa(work, jobs):
    print("Building Mesa Panfrost + full NIR ...", flush=True)
    build = work / "b"
    subprocess.run(["meson", "setup", "b", "mesa", *OPTIONS], cwd=work, check=True)
    subprocess.run(["ninja", "-C", "b", "-j", str(jobs), "src/panfrost/bifrost_compiler",
                    "src/panfrost/lib/libpanfrost_lib.a"], cwd=work, check=True)
    members = subprocess.check_output(["ar", "t", build / "src/compiler/nir/libnir.a"])
    if b"nir_stub.c.o" in members or b"nir.c.o" not in members:
        raise SystemExit("Mesa did not build full NIR")
    return build


def flags(build):
    # Derive ABI-sensitive macros (notably packed enums) from this Mesa build.
    db = json.loads((build / "compile_commands.json").read_text())
    command = next(i["command"] for i in db if i["file"].endswith("/pan_compiler.c"))
    defs = [s for s in shlex.split(command)
            if re.fullmatch(r"-D(?:HAVE_|USE_|MESA_DEBUG|UTIL_ARCH_)\w*(?:=[01])?", s)]
    if not any(d.startswith("-DHAVE_FUNC_ATTRIBUTE_PACKED") for d in defs):
        raise SystemExit("Missing packed-enum ABI flag")
    includes = """
        air/include air/src air/tests mesa/include mesa/src mesa/src/compiler
        mesa/src/compiler/nir mesa/src/panfrost mesa/src/panfrost/compiler
        mesa/src/panfrost/lib mesa/src/panfrost/model b/src b/src/compiler
        b/src/compiler/nir b/src/panfrost/compiler/bifrost b/src/panfrost/genxml
        b/src/util/format
    """.split()
    return ["-std=c++20", "-O1", "-pthread", "-DNDEBUG", "-DNM_AIR_HAS_MESA=1",
            "-Wno-c99-designator", "-Wno-reorder-init-list", *defs,
            *["-I" + p for p in includes]]


def compile_tests(work, build, jobs):
    cxx = shlex.split(os.environ.get("NATIVE_CXX", "clang++-14"))
    common = flags(build)
    inputs = [Path("air/src") / (name + ".cpp") for name in SOURCES]
    inputs += [HERE / (name + ".cpp") for name in TESTS]
    print("Building NativeMali and host probes ...", flush=True)

    def compile_one(src):
        subprocess.run([*cxx, *common, "-c", src, "-o", src.stem + ".o"],
                       cwd=work, check=True)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(compile_one, inputs))
    objects = [name + ".o" for name in SOURCES]
    # Fresh build, limited to the two Ninja targets above. Rescan circular
    # dependencies between static Mesa archives with a GNU linker group.
    archives = sorted((build / "src").rglob("lib*.a"))
    for test in TESTS:
        subprocess.run([*cxx, *objects, test + ".o", "-Wl,--start-group", *archives,
                        "-Wl,--end-group", "-lz", "-lzstd", "-ldl", "-lm", "-pthread",
                        "-ldrm", "-lexpat", "-o", test], cwd=work, check=True)


def exercise(work, out):
    # Two independent processes: no re-use of a compiler object or output file.
    for name in ("run1", "run2"):
        subprocess.run([work / TESTS[0], name], cwd=work, check=True)
    subprocess.run([work / TESTS[0], "variant", "--variant"], cwd=work, check=True)
    subprocess.run([work / TESTS[1]], cwd=work, check=True)
    files = ("shader.bin", "shader.disasm", "shader.nir")
    for name in files:
        digest = sha256(work / "run1" / name)
        if digest != sha256(work / "run2" / name):
            raise SystemExit(f"Non-reproducible output: {name}")
        variant = sha256(work / "variant" / name)
        if variant == digest:
            raise SystemExit(f"Changing ColorConvert_f32 did not change {name}")
        print(f"{digest}  {name}")
        print(f"{variant}  variant/{name}")
    (out / "variant").mkdir(parents=True, exist_ok=True)
    for name in files:
        shutil.copy2(work / "run1" / name, out / name)
        shutil.copy2(work / "variant" / name, out / "variant" / name)
    for name in TESTS:
        shutil.copy2(work / name, out / name)
    print("PASS: reproducible host-only output; no hardware execution")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path,
                        default=ROOT.parent / "Air6-Upstreams" / "NativeMali")
    parser.add_argument("--out", type=Path, default=ROOT / "build/gpu/valhall")
    parser.add_argument("-j", "--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("jobs must be positive")
    with tempfile.TemporaryDirectory(prefix="native-valhall-") as tmp:
        work = Path(tmp).resolve()
        extract(args.archives, work)
        build = build_mesa(work, args.jobs)
        compile_tests(work, build, args.jobs)
        exercise(work, args.out)


if __name__ == "__main__":
    main()
