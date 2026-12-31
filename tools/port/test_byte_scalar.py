from ctypes import CDLL, POINTER, addressof, c_uint16, cast, sizeof
from itertools import product
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.native_leaf import UnsupportedLeaf, lower
from tools.port.recompile import bind_probe, probe_leaf


FLAG_BITS = tuple(product((0, 1), repeat=4))  # incoming N, V, Z, C
GUARD_BEFORE, GUARD_AFTER = 0xA55A, 0x5AA5


def incoming_flags(n: int, v: int, z: int, c: int) -> int:
    return (n << 7) | (v << 6) | (z << 1) | c


def compile_frameless(image_hex: str, ret: str = "RTL") -> tuple[str, tuple[int, ...]]:
    image = bytes.fromhex(image_hex)
    leaf = probe_leaf(0xC00000, 0xC00000 + len(image), ret, frameless=True)
    leaf, slots = bind_probe(image, leaf)
    return lower(image, leaf), slots


class ByteScalarTests(TestCase):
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

    def test_m8_memory_scalar_semantics(self):
        # REP #$31; SEP #$20; LDA $2100; STA $2200; STZ $2300; REP #$20; RTL
        code, slots = compile_frameless(
            "c2 31 e2 20 ad 00 21 8d 00 22 9c 00 23 c2 20 6b")
        self.assertEqual(slots, (0x2100, 0x2200, 0x2300))
        library, leaf = self.host_probe_leaf(code)
        a_words = tuple((hi << 8) | lo for hi in (0x12, 0xA5, 0xFF)
                        for lo in (0x55, 0xAA))
        source_words = tuple((hi << 8) | lo for hi in (0x34, 0xFF)
                             for lo in (0x00, 0x01, 0x7F, 0x80, 0xFF))
        sta_words = (0x5A11, 0xC3EE)
        stz_words = (0x6D22, 0xF099)
        xy_words = ((0x1234, 0x5678), (0x8001, 0x7FFE))
        cases = 0
        for a_in, source, sta_in, stz_in, (x_in, y_in) in product(
                a_words, source_words, sta_words, stz_words, xy_words):
            loaded = source & 0xFF
            expected_a = (a_in & 0xFF00) | loaded
            expected_sta = (sta_in & 0xFF00) | loaded
            expected_stz = stz_in & 0xFF00
            for n, v, z, c in FLAG_BITS:
                flags = incoming_flags(n, v, z, c)
                expected_flags = ((v << 6) | ((loaded >> 7) << 7)
                                  | ((loaded == 0) << 1))
                with self.subTest(a=a_in, source=source, sta=sta_in, stz=stz_in,
                                  x=x_in, y=y_in, flags=flags):
                    buffer, out = self.guarded_out(
                        0xDEAD, 0xBEEF, flags, source, sta_in, stz_in)
                    self.assertEqual(leaf(a_in, x_in, y_in, out), expected_a)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], x_in)
                    self.assertEqual(buffer[2], y_in)
                    self.assertEqual(buffer[3], expected_flags)
                    self.assertEqual(buffer[4], source)
                    self.assertEqual(buffer[5], expected_sta)
                    self.assertEqual(buffer[6], expected_stz)
                cases += 1
        self.assertEqual(cases, 7_680)

    def test_xba_around_m8_immediate_load(self):
        xba_words = (0x1200, 0x3401, 0x567F, 0x7880, 0x9AFF,
                     0xBC00, 0xDE01, 0xF07F, 0x0080, 0xFFFF)
        self.assertGreaterEqual(len(xba_words), 8)
        self.assertLessEqual({0x00, 0x01, 0x7F, 0x80, 0xFF},
                             {word & 0xFF for word in xba_words})
        immediates = (0x00, 0x01, 0x7F, 0x80, 0xFF)
        xy_words = ((0x1234, 0x5678), (0xFFFF, 0x8000))
        cases = 0
        for immediate in immediates:
            # REP #$31; SEP #$20; XBA; LDA #imm; XBA; REP #$20; RTL
            code, slots = compile_frameless(
                f"c2 31 e2 20 eb a9 {immediate:02x} eb c2 20 6b")
            self.assertEqual(slots, ())
            library, leaf = self.host_probe_leaf(code)
            for word, (x_in, y_in) in product(xba_words, xy_words):
                low = word & 0xFF
                expected_a = (immediate << 8) | low
                for n, v, z, c in FLAG_BITS:
                    flags = incoming_flags(n, v, z, c)
                    expected_flags = ((v << 6) | ((low >> 7) << 7)
                                      | ((low == 0) << 1))
                    with self.subTest(immediate=immediate, word=word,
                                      x=x_in, y=y_in, flags=flags):
                        buffer, out = self.guarded_out(0xDEAD, 0xBEEF, flags)
                        self.assertEqual(leaf(word, x_in, y_in, out), expected_a)
                        self.assert_guards(buffer)
                        self.assertEqual(buffer[1], x_in)
                        self.assertEqual(buffer[2], y_in)
                        self.assertEqual(buffer[3], expected_flags)
                    cases += 1
        self.assertEqual(cases, 1_600)

    def test_branch_width_conflict_and_overlapping_scalars_rejected(self):
        # BEQ skips SEP #$20, joining a path where LDA $2100 sees M8 with
        # the fallthrough M16 path at the same instruction.
        with self.subTest(cause="branch around SEP joins conflicting M widths"), \
                self.assertRaisesRegex(UnsupportedLeaf, "inconsistent width"):
            compile_frameless("c2 31 f0 02 e2 20 ad 00 21 c2 20 6b")
        # Adjacent unaligned absolute words overlap as scalar storage.
        with self.subTest(cause="overlapping absolute scalar slots"), \
                self.assertRaisesRegex(UnsupportedLeaf, "overlapping or reserved scalar"):
            compile_frameless("c2 31 e2 20 ad 00 22 ad 01 22 c2 20 6b")
