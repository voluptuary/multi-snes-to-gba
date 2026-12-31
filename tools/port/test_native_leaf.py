from ctypes import CDLL, POINTER, addressof, c_uint16, cast, sizeof
from itertools import product
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.native_leaf import CallBinding, Leaf, UnsupportedLeaf, lower
from tools.port.recompile import bind_probe, probe_leaf


WORDS = (0, 1, 2, 0x7ffe, 0x7fff, 0x8000, 0x8001, 0xfffe, 0xffff)
FLAG_BITS = tuple(product((0, 1), repeat=4))  # incoming N, V, Z, C
GUARD_BEFORE, GUARD_AFTER = 0xA55A, 0x5AA5


def incoming_flags(n: int, v: int, z: int, c: int) -> int:
    return (n << 7) | (v << 6) | (z << 1) | c


def compile_frameless(image_hex: str, ret: str) -> tuple[str, tuple[int, ...]]:
    image = bytes.fromhex(image_hex)
    leaf = probe_leaf(0xC00000, 0xC00000 + len(image), ret, frameless=True)
    leaf, slots = bind_probe(image, leaf)
    return lower(image, leaf), slots


def compile_body(body: str, *, calls=None) -> str:
    image = bytes.fromhex("c2 31 0b 48 7b 69 f0 ff 5b 68 " + body + " 2b 60")
    leaf = Leaf(0xc00000, 0xc00000+len(image),
                "uint16_t probe(uint16_t input, uint16_t delta)",
                {"a": "input", "x": "delta"}, {}, {}, {}, "RTS", calls=calls or {})
    return lower(image, leaf)


class NativeLeafTests(TestCase):
    def test_descending_word_stores(self):
        body = ("c2 31 a2 04 00 8a 69 02 00 9d 00 28 ca ca 10 f5 "
                "a2 02 00 a9 fe ff 9d 00 29 9e 00 2a ca ca 10 f6 60")
        code, slots = compile_frameless(body, "RTS")
        self.assertEqual(slots, (0x2800, 0x2802, 0x2804, 0x2900, 0x2902, 0x2a00, 0x2a02))
        library, call = self.host_probe_leaf(code)
        buffer, out = self.guarded_out(0x1d00, 0, 0xc3, *([0x5555]*7))
        self.assertEqual(call(1, 2, 3, out), 0xfffe)
        self.assertEqual(out[:10], [0xfffe, 3, 0x80, 2, 4, 6, 0xfffe, 0xfffe, 0, 0])
        self.assert_guards(buffer)
        for before, after in (("04 00", "05 00"), ("00 28", "fc ff"), ("10 f5", "10 f6"),
                              ("ca ca", "ca ea"), ("00 2a", "01 29"), ("c2 31", "c2 31 38")):
            with self.assertRaises(UnsupportedLeaf):
                compile_frameless(body.replace(before, after), "RTS")

    def test_pretested_parallel_word_fills(self):
        body = "c2 31 a0 00 00 80 0d 98 0a aa 9e 00 21 a9 ff ff 9d 00 22 c8 c0 02 00 90 ee 6b"
        code, slots = compile_frameless(body, "RTL")
        self.assertEqual(slots, (0x2100, 0x2102, 0x2200, 0x2202))
        library, call = self.host_probe_leaf(code)
        buffer, out = self.guarded_out(0x1d00, 0, 0xc0, 1, 2, 3, 4)
        self.assertEqual(call(0, 0, 0, out), 0xffff)
        self.assertEqual(out[:7], [2, 2, 0x43, 0, 0, 65535, 65535])
        self.assert_guards(buffer)
        for before, after in (("00 22", "03 21"), ("00 22", "fe ff"), ("02 00", "00 00"),
                              ("c8 c0", "88 c0"), ("90 ee", "90 ef")):
            with self.assertRaises(UnsupportedLeaf):
                compile_frameless(body.replace(before, after), "RTL")

    def test_rep_join_keeps_hidden_accumulator_and_path_flags(self):
        code, _ = compile_frameless("c2 31 f0 04 e2 20 a9 ff c2 20 6b", "RTL")
        library, call = self.host_probe_leaf(code)
        for flags, expected, status in ((0x40, 0x12ff, 0xc0), (0x42, 0x1234, 0x42)):
            buffer, out = self.guarded_out(0x1d00, 0, flags)
            self.assertEqual(call(0x1234, 5, 6, out), expected)
            self.assertEqual(out[:3], [5, 6, status])
            self.assert_guards(buffer)
        for mask in ("e2 30", "e2 10"):
            with self.assertRaisesRegex(UnsupportedLeaf, "inconsistent width"):
                compile_frameless(f"c2 31 f0 02 {mask} c2 20 6b", "RTL")

    def test_overlapping_mvn_propagates_the_zero_seed(self):
        body = "c2 31 9c 00 28 a2 00 28 a0 01 28 a9 03 00 54 7e 7e a9 00 80 60"
        code, slots = compile_frameless(body, "RTS")
        self.assertEqual(slots, (0x2800, 0x2802, 0x2804))
        library, call = self.host_probe_leaf(code)
        buffer, out = self.guarded_out(0x1d00, 0, 0x41, 0xffff, 0xffff, 0xabcd)
        self.assertEqual(call(1, 2, 3, out), 0x8000)
        self.assertEqual(out[:6], [0x2804, 0x2805, 0xc0, 0, 0, 0xab00])
        self.assert_guards(buffer)
        for before, after in (("01 28", "02 28"), ("7e 7e", "7f 7e"), ("03 00", "ff ff")):
            with self.assertRaises(UnsupportedLeaf):
                compile_frameless(body.replace(before, after), "RTS")

    def test_m8_does_not_shorten_index_stores(self):
        code, slots = compile_frameless("c2 31 e2 20 8e 10 20 8c 12 20 c2 20 6b", "RTL")
        library, call = self.host_probe_leaf(code)
        buffer, out = self.guarded_out(0x1d00, 0, 0xc3, 0, 0)
        call(0, 0x1234, 0xabcd, out)
        self.assertEqual(out[:5], [0x1234, 0xabcd, 0xc2, 0x1234, 0xabcd])
        self.assert_guards(buffer)

    def test_bra_skips_word_path_while_accumulator_is_short(self):
        code, _ = compile_frameless("c2 31 f0 06 e2 20 a9 80 80 05 a9 34 12 e2 20 c2 20 6b", "RTL")
        library, call = self.host_probe_leaf(code)
        for z, expected, flags in ((0, 0xab80, 0xc0), (2, 0x1234, 0x40)):
            buffer, out = self.guarded_out(0x1500, 0, z | 0x41)
            self.assertEqual(call(0xab00, 3, 4, out), expected)
            self.assertEqual(out[:3], [3, 4, flags])
            self.assert_guards(buffer)
        for body in ("80 01 ea", "f0 01 a9 12 00", "80 20", "f0 02 e2 20 a9 12"):
            with self.assertRaises(UnsupportedLeaf):
                compile_frameless(f"c2 31 {body} 6b", "RTL")

    def host_probe(self, code):
        so = Path(self.enterContext(TemporaryDirectory())) / "probe.so"
        run(["cc", "-std=c11", "-Werror", "-Wall", "-Wextra", "-shared", "-fPIC",
             "-x", "c", "-", "-o", so], input="#include <stdint.h>\n"+code,
            text=True, check=True)
        library = CDLL(str(so))
        library.probe.argtypes = (c_uint16, c_uint16)
        library.probe.restype = c_uint16
        return library

    def host_probe_leaf(self, code, name="leaf_c00000"):
        so = Path(self.enterContext(TemporaryDirectory())) / "leaf.so"
        run(["cc", "-std=c11", "-Werror", "-Wall", "-Wextra", "-shared", "-fPIC",
             "-x", "c", "-", "-o", so], input="#include <stdint.h>\n"+code,
            text=True, check=True)
        library = CDLL(str(so))
        function = getattr(library, name)
        function.argtypes = (c_uint16, c_uint16, c_uint16, POINTER(c_uint16))
        function.restype = c_uint16
        return library, function

    def guarded_out(self, *words):
        """Place sentinel words on both sides of a bounded out[] array."""
        buffer = (c_uint16 * (len(words)+2))(GUARD_BEFORE, *words, GUARD_AFTER)
        out = cast(addressof(buffer)+sizeof(c_uint16), POINTER(c_uint16))
        return buffer, out

    def assert_guards(self, buffer):
        self.assertEqual(buffer[0], GUARD_BEFORE)
        self.assertEqual(buffer[-1], GUARD_AFTER)

    def test_signed_index_call(self):
        for index in (0, 10, 0x771a):
            body = bytes.fromhex(f"c2 31 a9 {index & 255:02x} {index >> 8:02x} 22 0a 00 c0 6b")
            image = body + bytes.fromhex("aa bd e4 88 29 ff 00 89 80 00 f0 03 09 00 ff 6b")
            caller = probe_leaf(0xc00000, 0xc0000a, "RTL", frameless=True)
            leaf, slots = bind_probe(image, caller)
            self.assertEqual(slots, (0x88e4+index,))
            library, call = self.host_probe_leaf(lower(image, leaf))
            for low, high in product(range(256), (0, 0xff00)):
                buffer, out = self.guarded_out(0x1500, 0, 0x41, high | low)
                self.assertEqual(call(7, 8, 9, out), low if low < 128 else low+0xff00)
                self.assertEqual(out[:4], [index, 9, 0x42 if low < 128 else 0xc0, high | low])
                self.assert_guards(buffer)

    def test_unproven_index_call(self):
        helper = bytes.fromhex("aa bd e4 88 29 ff 00 89 80 00 f0 03 09 00 ff 6b")
        for prefix, target in (("a9 1b 77", helper), ("a9 ff ff", helper),
                               ("f0 03 a9 01 00", helper), ("ea", helper),
                               ("a9 01 00", helper[:-2]+b"\x00\x6b")):
            offset = len(bytes.fromhex(prefix))+7
            body = bytes.fromhex(f"c2 31 {prefix} 22 {offset:02x} 00 c0 6b")
            leaf = probe_leaf(0xc00000, 0xc00000+offset, "RTL", frameless=True)
            with self.assertRaisesRegex(UnsupportedLeaf, "unresolved call ABI"):
                lower(body+target, bind_probe(body+target, leaf)[0])

    def test_constant_x_word_alias_and_joins(self):
        code, slots = compile_frameless("c2 31 a2 01 00 9d fd ff ad fe ff 6b", "RTL")
        self.assertEqual(slots, (0xfffe,))
        library, call = self.host_probe_leaf(code)
        buffer, out = self.guarded_out(0x1500, 0, 0, 7)
        self.assertEqual(call(0xabcd, 0, 0, out), 0xabcd)
        self.assertEqual(out[3], 0xabcd)
        self.assert_guards(buffer)
        for prefix in ("a2 02 00", "a2 03 00", "a2 01 00 e8", "f0 03 a2 01 00",
                       "a2 01 00 f0 03 a2 00 00"):
            with self.assertRaisesRegex(UnsupportedLeaf, "unbound read"):
                compile_frameless(f"c2 31 {prefix} bd fd ff 6b", "RTL")

    def test_pretested_word_fill(self):
        template = "c2 31 a0 f8 ff a2 00 00 80 09 a9 ab cd 99 00 00 c8 c8 e8 e0 04 00 90 f2 6b"
        code, slots = compile_frameless(template, "RTL")
        self.assertEqual(slots, tuple(range(0xfff8, 0x10000, 2)))
        library, call = self.host_probe_leaf(code)
        buffer, out = self.guarded_out(0x1500, 0, 0xc0, 1, 2, 3, 4)
        self.assertEqual(call(7, 8, 9, out), 0xcdab)
        self.assertEqual(out[:7], [4, 0, 0x43] + [0xcdab]*4)
        self.assert_guards(buffer)
        for before, after in (("f8 ff", "f9 ff"), ("04 00", "00 00"), ("e8", "ea"),
                              ("80 09", "80 08"), ("90 f2", "90 f3"), ("c8 c8", "c8 88")):
            with self.assertRaises(UnsupportedLeaf):
                compile_frameless(template.replace(before, after), "RTL")

    def test_frameless_store_abi(self):
        code, slots = compile_frameless("c2 31 8d 00 20 6b", "RTL")
        self.assertEqual(slots, (0x2000,))
        library, store = self.host_probe_leaf(code)
        store_guard = 0x3CC3
        cases = 0
        for a, x, y in product(WORDS, repeat=3):
            for n, v, z, c in FLAG_BITS:
                flags = incoming_flags(n, v, z, c)
                with self.subTest(a=a, x=x, y=y, flags=flags):
                    buffer, out = self.guarded_out(0xDEAD, 0xBEEF, flags, store_guard)
                    self.assertEqual(store(a, x, y, out), a)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], x)  # out[0] = X result
                    self.assertEqual(buffer[2], y)  # out[1] = Y result
                    self.assertEqual(buffer[3], (n << 7) | (v << 6) | (z << 1))
                    self.assertEqual(buffer[3] & 0xC3, (n << 7) | (v << 6) | (z << 1))
                    self.assertEqual(buffer[4], a)  # bound word written from A
                cases += 1
        self.assertEqual(cases, len(WORDS)**3 * 16)

    def test_frameless_compare_flags(self):
        code, slots = compile_frameless("c2 31 ad 00 20 c9 00 80 60", "RTS")
        self.assertEqual(slots, (0x2000,))
        library, compare = self.host_probe_leaf(code)
        cases = 0
        for word, x, y in product(WORDS, repeat=3):
            for n, v, z, c in FLAG_BITS:
                flags = incoming_flags(n, v, z, c)
                diff = (word-0x8000) & 0xFFFF
                carry = int(word >= 0x8000)
                negative = diff >> 15
                zero = int(word == 0x8000)
                expected = (n << 7) | (v << 6) | (z << 1) | c
                with self.subTest(word=word, x=x, y=y, flags=flags):
                    # Input A differs from the bound word so LDA must replace it.
                    buffer, out = self.guarded_out(0xDEAD, 0xBEEF, expected, word)
                    first = (word ^ 0x5A5A) & 0xFFFF
                    self.assertEqual(compare(first, x, y, out), word)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], x)
                    self.assertEqual(buffer[2], y)
                    self.assertEqual(buffer[3],
                                     (v << 6) | carry | (negative << 7) | (zero << 1))
                    self.assertEqual(buffer[3] & 0xC3,
                                     (v << 6) | carry | (negative << 7) | (zero << 1))
                    self.assertEqual(buffer[4], word)
                cases += 1
        self.assertEqual(cases, len(WORDS)**3 * 16)

    def test_frameless_inherited_flag_branch_before_load(self):
        # REP #$31; BVS +3; LDA #$0002; RTL. BVS tests incoming V before any load.
        code, slots = compile_frameless("c2 31 70 03 a9 02 00 6b", "RTL")
        self.assertEqual(slots, ())
        library, branch = self.host_probe_leaf(code)
        cases = 0
        for first in WORDS:
            for n, v, z, c in FLAG_BITS:
                flags = incoming_flags(n, v, z, c)
                with self.subTest(first=first, flags=flags):
                    buffer, out = self.guarded_out(0xDEAD, 0xBEEF, flags)
                    self.assertEqual(branch(first, 0x7FFE, 0x8001, out), first if v else 2)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], 0x7FFE)
                    self.assertEqual(buffer[2], 0x8001)
                    expected = ((n << 7) | (v << 6) | (z << 1)) if v else 0
                    self.assertEqual(buffer[3], expected)
                cases += 1
        self.assertEqual(cases, len(WORDS) * 16)

    def test_frameless_rejects_frame_contract_violations(self):
        for cause, body in (
            ("direct page load", "c2 31 a5 02 6b"),
            ("direct page store", "c2 31 85 02 6b"),
            ("unmatched PLD", "c2 31 2b 6b"),
            ("SEP width change", "c2 31 e2 20 6b"),
            ("REP changes other flags", "c2 31 c2 21 6b"),
        ):
            with self.subTest(cause=cause), self.assertRaises(UnsupportedLeaf):
                compile_frameless(body, "RTL")

    def test_redundant_width_masks_preserve_arithmetic_flags(self):
        for mask in ("10", "20", "30"):
            code, _ = compile_frameless(f"c2 31 c2 {mask} 6b", "RTL")
            library, run_leaf = self.host_probe_leaf(code)
            for flags in (incoming_flags(*bits) for bits in FLAG_BITS):
                buffer, out = self.guarded_out(0x1d00, 0, flags)
                self.assertEqual(run_leaf(0x9876, 0x4321, 0xabcd, out), 0x9876)
                self.assertEqual(list(buffer[1:4]), [0x4321, 0xabcd, flags & ~1])
                self.assert_guards(buffer)

    def test_frameless_branch_return_conventions(self):
        for ret, final in (("RTS", "60"), ("RTL", "6b")):
            code, slots = compile_frameless(f"c2 31 f0 03 a9 02 00 {final}", ret)
            self.assertEqual(slots, ())
            library, branch = self.host_probe_leaf(code)
            cases = 0
            for first in WORDS:
                for n, v, z, c in FLAG_BITS:
                    flags = incoming_flags(n, v, z, c)
                    with self.subTest(ret=ret, first=first, flags=flags):
                        buffer, out = self.guarded_out(0xDEAD, 0xBEEF, flags)
                        self.assertEqual(branch(first, 0x1234, 0x5678, out),
                                         first if z else 2)
                        self.assert_guards(buffer)
                        self.assertEqual(buffer[1], 0x1234)
                        self.assertEqual(buffer[2], 0x5678)
                        expected = ((n << 7) | (v << 6) | (z << 1)) if z else (v << 6)
                        self.assertEqual(buffer[3], expected)
                    cases += 1
            self.assertEqual(cases, len(WORDS) * 16)
        for ret, image_hex in (("RTL", "c2 31 f0 03 a9 02 00 60"),
                               ("RTS", "c2 31 f0 03 a9 02 00 6b")):
            with self.subTest(wrong_return=ret), self.assertRaises(UnsupportedLeaf):
                compile_frameless(image_hex, ret)
        with self.subTest(cause="branch into immediate operand"), \
                self.assertRaises(UnsupportedLeaf):
            compile_frameless("c2 31 f0 01 a9 02 00 60", "RTS")

    def test_frameless_bcs_ignores_incoming_carry(self):
        # REP #$31 clears carry, so the first instruction BCS must not take
        # even when the caller supplies C=1 in the incoming flag word.
        code, slots = compile_frameless("c2 31 b0 03 a9 02 00 6b", "RTL")
        self.assertEqual(slots, ())
        library, branch = self.host_probe_leaf(code)
        cases = 0
        for first in WORDS:
            for n, v, z, c in FLAG_BITS:
                flags = incoming_flags(n, v, z, c)
                with self.subTest(first=first, flags=flags):
                    buffer, out = self.guarded_out(0xDEAD, 0xBEEF, flags)
                    self.assertEqual(branch(first, 0x7FFE, 0x8001, out), 2)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], 0x7FFE)
                    self.assertEqual(buffer[2], 0x8001)
                    self.assertEqual(buffer[3], v << 6)
                cases += 1
        self.assertEqual(cases, len(WORDS) * 16)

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
