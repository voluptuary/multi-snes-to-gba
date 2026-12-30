from ctypes import CDLL, c_uint16
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.native_leaf import Leaf, UnsupportedLeaf, lower


def compile_body(body: str) -> str:
    image = bytes.fromhex("c2 31 0b 48 7b 69 f0 ff 5b 68 " + body + " 2b 60")
    leaf = Leaf(0xc00000, 0xc00000+len(image),
                "uint16_t probe(uint16_t input, uint16_t delta)",
                {"a": "input", "x": "delta"}, {}, {}, {}, "RTS")
    return lower(image, leaf)


class NativeLeafTests(TestCase):
    def test_index_bounds_must_hold_on_both_paths(self):
        image = bytes.fromhex("c2 31 0b 48 7b 69 f0 ff 5b 68 c9 00 00 "
                              "f0 03 a2 00 00 bd 00 e0 29 ff 00 2b 60")
        leaf = Leaf(0xc00000, 0xc00000+len(image), "uint16_t test(void)",
                    {"a": "input", "x": "index"}, {}, {}, {0xe000: ("ring", 4096)}, "RTS")
        with self.assertRaises(UnsupportedLeaf):
            lower(image, leaf)

    def test_carry_propagates_across_word_wrap_and_selects_branch(self):
        code = compile_body("86 02 18 65 02 90 03 69 00 00")
        with TemporaryDirectory() as tmp:
            so = Path(tmp) / "probe.so"
            run(["cc", "-std=c11", "-Werror", "-Wall", "-Wextra", "-shared", "-fPIC",
                 "-x", "c", "-", "-o", so], input="#include <stdint.h>\n"+code,
                text=True, check=True)
            function = CDLL(str(so)).probe
            function.argtypes = (c_uint16, c_uint16)
            function.restype = c_uint16
            for left, right, expected in ((1, 0, 1), (0xfffe, 1, 0xffff),
                                          (0xffff, 1, 1), (0xfffe, 5, 4)):
                self.assertEqual(function(left, right), expected)

    def test_unverified_paths_are_blockers(self):
        for cause, body in (
            ("width change", "e2 20"),
            ("unbound load", "ad 65 00"),
            ("unbound store", "8d 00 21"),
            ("caller memory", "85 10"),
            ("overlapping words", "85 03"),
            ("uninitialized carry", "69 01 00"),
            ("uninitialized on one path", "c9 00 00 f0 02 85 02 a5 02"),
            ("branch into operand", "c9 00 00 f0 01 a9 00 00"),
            ("backward edge", "80 fe"),
            ("escaping edge", "80 20"),
            ("indirect jump", "6c 00 00"),
            ("missing callee", "22 00 00 c0"),
        ):
            with self.subTest(cause=cause), self.assertRaises(UnsupportedLeaf):
                compile_body(body)
