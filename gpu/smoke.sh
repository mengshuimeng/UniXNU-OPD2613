#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
air="${1:-../NativeMetal-HEAD}/cpp/air-to-nir"
out=build/gpu
mkdir -p "$out"
export TMPDIR="$PWD/$out"
g++ -std=c++17 -I"$air/include" -I"$air/tests" gpu/parser_smoke.cpp \
    "$air/src/mtlb_parser.cpp" "$air/src/bitcode_reader.cpp" -o "$out/parser_smoke"
"$out/parser_smoke"
