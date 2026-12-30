from ctypes import CDLL, c_uint16
from itertools import product
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.native_leaf import CallBinding, Leaf, UnsupportedLeaf, lower


WORDS = (0, 1, 2, 0x7ffe, 0x7fff, 0x8000, 0x8001, 0xfffe, 0xffff)


def compile_body(body: str, *, calls=None) -> str:
    image = bytes.fromhex("c2 31 0b 48 7b 69 f0 ff 5b 68 " + body + " 2b 60")
    leaf = Leaf(0xc00000, 0xc00000+len(image),
                "uint16_t probe(uint16_t input, uint16_t delta)",
                {"a": "input", "x": "delta"}, {}, {}, {}, "RTS", calls=calls or {})
    return lower(image, leaf)


class NativeLeafTests(TestCase):
    def host_probe(self, code):
        so = Path(self.enterContext(TemporaryDirectory())) / "probe.so"
        run(["cc", "-std=c11", "-Werror", "-Wall", "-Wextra", "-shared", "-fPIC",
             "-x", "c", "-", "-o", so], input="#include <stdint.h>\n"+code,
            text=True, check=True)
        library = CDLL(str(so))
        library.probe.argtypes = (c_uint16, c_uint16)
        library.probe.restype = c_uint16
        return library

    def test_signed_arithmetic_branches(self):
        # STX $02; CLC/ADC or SEC/SBC. Branch on V, then N on both
        # paths before loading the result tag $6000 | (V << 1) | N.
        bodies = {
            "adc": "86 02 18 65 02 50 0c "
                   "30 05 a9 02 60 80 0f a9 03 60 80 0a "
                   "30 05 a9 00 60 80 03 a9 01 60",
            "sbc": "86 02 38 e5 02 70 0c "
                   "10 05 a9 01 60 80 0f a9 00 60 80 0a "
                   "10 05 a9 03 60 80 03 a9 02 60",
        }
        for op, body in bodies.items():
            probe = self.host_probe(compile_body(body)).probe
            for left, right in product(WORDS, repeat=2):
                a, b = (word if word < 32768 else word-65536 for word in (left, right))
                result = a+b if op == "adc" else a-b
                overflow = not -32768 <= result <= 32767
                negative = (result & 0xffff) >> 15
                with self.subTest(op=op, left=left, right=right):
                    self.assertEqual(probe(left, right), 0x6000 | (overflow << 1) | negative)

    def test_xba_bmi_tests_new_low_byte(self):
        # STX $02; XBA; BMI done; LDA $02. Include opposing byte signs.
        probe = self.host_probe(compile_body("86 02 eb 30 02 a5 02")).probe
        for word in (*WORDS, 0x0080, 0x807f, 0x7f80, 0x80ff):
            swapped = int.from_bytes(word.to_bytes(2, "little"), "big")
            self.assertEqual(probe(word, 0x1234), swapped if swapped & 0x80 else 0x1234)

    def test_bound_call_arguments_and_saved_accumulator(self):
        stub = """
        uint16_t first, second, count;
        static void record(uint16_t a, uint16_t x) {
            first = a;
            second = x;
            ++count;
        }
        """
        binding = CallBinding(("a", "local_2"), "record({}, {});")
        code = compile_body("86 02 85 04 22 34 12 c0 a5 04", calls={0xc01234: binding})
        library = self.host_probe(stub+code)
        first, second, count = (c_uint16.in_dll(library, name) for name in ("first", "second", "count"))
        for n, (a, x) in enumerate(product(WORDS, repeat=2), 1):
            with self.subTest(a=a, x=x):
                first.value, second.value = a ^ 0xffff, x ^ 0xffff
                self.assertEqual(library.probe(a, x), a)
                self.assertEqual((first.value, second.value, count.value), (a, x, n))

    def test_index_bounds_must_hold_on_both_paths(self):
        image = bytes.fromhex("c2 31 0b 48 7b 69 f0 ff 5b 68 c9 00 00 "
                              "f0 03 a2 00 00 bd 00 e0 29 ff 00 2b 60")
        leaf = Leaf(0xc00000, 0xc00000+len(image), "uint16_t test(void)",
                    {"a": "input", "x": "index"}, {}, {}, {0xe000: ("ring", 4096)}, "RTS")
        with self.assertRaises(UnsupportedLeaf):
            lower(image, leaf)

    def test_carry_propagates_across_word_wrap_and_selects_branch(self):
        code = compile_body("86 02 18 65 02 90 03 69 00 00")
        function = self.host_probe(code).probe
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
