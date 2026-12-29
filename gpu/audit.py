"""Offline OPD2613 source checks; no builds, device access or firmware I/O."""

import argparse
import json
from pathlib import Path
import re


ENTRIES = ("mtlb_parser.cpp", "bitcode_reader.cpp", "air_to_nir.cpp")
DEFAULT_ROOT = Path(__file__).resolve().parents[2]
TOKEN = re.compile(
    r'(?P<comment>/\*.*?\*/|//[^\n]*)|'
    r'(?P<literal>R"(?P<delim>[^ ()\\\s]{0,16})\(.*?\)(?P=delim)"|'
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\\n])*\')', re.S
)
INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^">]+)[">]')
VENDOR = re.compile(r'\b\w*(?:ir3|adreno|freedreno|a740|a750|pm4|ubwc)\w*\b', re.I)
MODEL = re.compile(
    r'\bVALHALL_MODEL\s*\(\s*PAN_PROD_ID\s*\(\s*11\s*,\s*8\s*,\s*3\s*\)'
    r'\s*,\s*\d+\s*,\s*"G615"\s*,'
)


def mask(text, keep_strings=False):
    """Ignore comments and literals without changing source coordinates."""
    def replace(match):
        if keep_strings and match["literal"]:
            return match[0]
        return re.sub(r"[^\n]", " ", match[0])
    return TOKEN.sub(replace, text)


def audit_frontend(root, entry):
    """Trace the entry and local headers; report direct symbol and include sites."""
    pending = [root / "src" / entry]
    seen = set()
    hits = []
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        source = path.read_text(encoding="utf-8")
        lines = mask(source, keep_strings=True).splitlines()
        for n, code in enumerate(mask(source).splitlines(), 1):
            include = INCLUDE.match(lines[n - 1]) if "#" in code else None
            if include:
                name = include[1]
                for base in (path.parent, root / "include", root / "src"):
                    candidate = (base / name).resolve()
                    if candidate.is_relative_to(root) and candidate.is_file():
                        pending.append(candidate)
                        break
                else:
                    if (name.startswith("air_to_nir/") or name.endswith(".inc")
                            or name == "air_to_nir_internal.hpp"):
                        raise FileNotFoundError(f"missing local include: {name}")
                symbols = [name] if VENDOR.search(name) else []
            else:
                symbols = sorted(set(VENDOR.findall(code)))
            for symbol in symbols:
                hits.append({"path": path.relative_to(root).as_posix(),
                             "line": n, "symbol": symbol})
    return {"files": sorted(p.relative_to(root).as_posix() for p in seen),
            "sites": hits}


def inspect(native, mesa):
    root = (native / "cpp/air-to-nir").resolve()
    front = {name: audit_frontend(root, name) for name in ENTRIES}
    pan = mesa / "src/panfrost"
    model = mask((pan / "model/pan_model.c").read_text(encoding="utf-8"), True)
    compiler = mask((pan / "compiler/pan_compiler.c").read_text(encoding="utf-8"))
    patterns = {
        "G615_valhall_11_8_3": (MODEL, model),
        "nir_entry": (r"\bpan_shader_compile\s*\(\s*nir_shader\s*\*", compiler),
        "bifrost_call": (r"\bbifrost_compile_shader_nir\s*\(", compiler),
    }
    markers = {}
    for name, (pattern, text) in patterns.items():
        match = re.search(pattern, text)
        markers[name] = text.count("\n", 0, match.start()) + 1 if match else None
    return {"mesa_lines": markers, "native_frontend": front}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, default=DEFAULT_ROOT / "NativeMetal-HEAD")
    parser.add_argument("--mesa", type=Path, default=DEFAULT_ROOT / "mesa-main")
    parser.add_argument("--strict", action="store_true",
                        help="also fail on Adreno references in AIR lowering")
    args = parser.parse_args()
    try:
        result = inspect(args.native, args.mesa)
    except (OSError, UnicodeError) as err:
        parser.error(str(err))
    print(json.dumps(result, indent=2))
    required = ENTRIES if args.strict else ENTRIES[:2]
    blockers = any(result["native_frontend"][name]["sites"] for name in required)
    return int(blockers or not all(result["mesa_lines"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
