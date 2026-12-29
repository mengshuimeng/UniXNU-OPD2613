"""Synthetic cases; no upstream checkout, GPU, network or packages required."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import audit
else:
    import audit


class SourceChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.air = self.root / "cpp/air-to-nir"
        self.src = self.air / "src"
        self.src.mkdir(parents=True)
        for filename in audit.ENTRIES:
            (self.src / filename).write_text("", encoding="utf-8")
        pan = self.root / "src/panfrost"
        (pan / "model").mkdir(parents=True)
        (pan / "compiler").mkdir()
        self.model = pan / "model/pan_model.c"
        self.model.write_text('VALHALL_MODEL(\nPAN_PROD_ID(11,8,3),4,"G615",x)', encoding="utf-8")
        (pan / "compiler/pan_compiler.c").write_text(
            "void pan_shader_compile(nir_shader *x) { bifrost_compile_shader_nir(x); }",
            encoding="utf-8")

    def exit_code(self, *opts):
        argv = ["audit", "--native", str(self.root), "--mesa", str(self.root), *opts]
        with patch("sys.argv", argv), redirect_stdout(StringIO()):
            return audit.main()

    def test_lowering_blocker_and_position(self):
        (self.src / "air_to_nir.cpp").write_text(
            '/* adreno\nir3 */ "quoted \\"pm4" // a750\nR"x(ubwc)x";\n'
            '_nir_build_bindless_resource_ir3();\n', encoding="utf-8")
        report = audit.inspect(self.root, self.root)
        hits = report["native_frontend"]["air_to_nir.cpp"]["sites"]
        self.assertEqual([(s["symbol"], s["line"]) for s in hits],
                         [("_nir_build_bindless_resource_ir3", 4)])
        self.assertEqual(self.exit_code(), 0)
        self.assertEqual(self.exit_code("--strict"), 1)

    def test_transitive_dependency_with_cycle(self):
        (self.src / "mtlb_parser.cpp").write_text('#include "a.h"\n', encoding="utf-8")
        (self.src / "a.h").write_text('#include "b.h"\n', encoding="utf-8")
        (self.src / "b.h").write_text('#include "a.h"\n#include <freedreno/ir3/api.h>',
                                      encoding="utf-8")
        self.assertEqual(self.exit_code(), 1)

    def test_g715_is_not_g615(self):
        self.model.write_text('// VALHALL_MODEL(PAN_PROD_ID(11,8,3),4,"G615",x)\n'
                              'VALHALL_MODEL(PAN_PROD_ID(11,8,2),4,"G715",x)', encoding="utf-8")
        self.assertEqual(self.exit_code(), 1)

    def test_missing_local_header(self):
        (self.src / "air_to_nir.cpp").write_text('#include "air_to_nir_internal.hpp"',
                                                 encoding="utf-8")
        with self.assertRaises(FileNotFoundError):
            audit.inspect(self.root, self.root)


if __name__ == "__main__":
    unittest.main()
