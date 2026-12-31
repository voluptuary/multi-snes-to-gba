"""Synthetic host checks for 16-bit rotate carry/N/Z/V semantics.

Tiny HiROM images place a bare M16/X16 DBR=$7E PBR=$C0 RTL routine at
$C0:0110. No game images, cartridges, emulators or ARM tools are used.
"""
from ctypes import CDLL, POINTER, addressof, c_uint16, cast, sizeof
from itertools import product
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.disasm.hirom import trace
from tools.port.native_calls import CallGraph
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.snes_to_gba import plan


ROUTINE = 0xC00110
GUARD_BEFORE, GUARD_AFTER = 0xA55A, 0x5AA5
FLAG_BITS = tuple(product((0, 1), repeat=4))  # incoming N, V, Z, C
# Ten words including the required 0, 1, $7FFF, $8000 and $FFFF boundaries.
WORDS = (
    0x0000, 0x0001, 0x0002, 0x4000, 0x7FFF,
    0x8000, 0x8001, 0xC000, 0xAA55, 0xFFFF,
)
XY_PAIRS = ((0x1234, 0x5678), (0xFEDC, 0x89AB))
SCALAR_A = 0xA5C3
ACCUMULATOR_GUARD = 0xDEAD


def incoming_flags(n: int, v: int, z: int, c: int) -> int:
    return (n << 7) | (v << 6) | (z << 1) | c


def rotated(op: str, word: int, carry: int) -> tuple[int, int]:
    """Independent 16-bit ROL/ROR result and outgoing carry."""
    if op == "ROL":
        result = ((word << 1) & 0xFFFF) | carry
        out_carry = (word >> 15) & 1
    else:
        result = ((word >> 1) | (carry << 15)) & 0xFFFF
        out_carry = word & 1
    return result, out_carry


def program(body: str):
    """Minimal HiROM image with a JSL root at $C0:0100 and body at $C0:0110."""
    image = bytearray(65536)
    image[0x100:0x105] = bytes.fromhex("22 10 01 c0 6b")
    data = bytes.fromhex(body)
    image[0x110:0x110+len(data)] = data
    return bytes(image), trace(image, [(0xc00100, 0)], {})


class ShiftFlagTests(TestCase):
    def compile_host(self, body: str):
        image, graph = program(body)
        routines, summary = plan(image, graph, (ROUTINE,))
        self.assertEqual(summary["excluded"], {})
        folder = Path(self.enterContext(TemporaryDirectory()))
        binary = folder / "shift-flags.so"
        source = ("#include <stdint.h>\n"
                  + "".join(code for _, code, _ in routines.values()))
        run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
             "-fPIC", "-shared", "-x", "c", "-", "-o", binary],
            input=source, text=True, check=True)
        library = CDLL(str(binary))
        function = library.leaf_c00110
        function.argtypes = (c_uint16, c_uint16, c_uint16, POINTER(c_uint16))
        function.restype = c_uint16
        return function, summary

    def guarded_out(self, x_in: int, y_in: int, flags: int, slot: int):
        """Sentinel before out[0] and after the tested out[] words."""
        buffer = (c_uint16*6)(
            GUARD_BEFORE, x_in, y_in, flags, slot, GUARD_AFTER)
        out = cast(addressof(buffer)+sizeof(c_uint16), POINTER(c_uint16))
        return buffer, out

    def assert_guards(self, buffer):
        self.assertEqual(buffer[0], GUARD_BEFORE)
        self.assertEqual(buffer[-1], GUARD_AFTER)

    def test_accumulator_rol_ror_matrix(self):
        cases = 0
        for mnemonic, body in (("ROL", "2a 6b"), ("ROR", "6a 6b")):
            function, summary = self.compile_host(body)
            self.assertEqual(
                summary["routines"]["leaf_c00110"]["words"], [])
            for word, (x_in, y_in), (n, v, z, c) in product(
                    WORDS, XY_PAIRS, FLAG_BITS):
                result, carry = rotated(mnemonic, word, c)
                expected_flags = (carry | (v << 6)
                                  | (((result >> 15) & 1) << 7)
                                  | ((result == 0) << 1))
                flags = incoming_flags(n, v, z, c)
                with self.subTest(op=mnemonic, word=word, xy=(x_in, y_in),
                                  n=n, v=v, z=z, c=c):
                    buffer, out = self.guarded_out(
                        x_in, y_in, flags, ACCUMULATOR_GUARD)
                    self.assertEqual(function(word, x_in, y_in, out), result)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], x_in)
                    self.assertEqual(buffer[2], y_in)
                    self.assertEqual(buffer[3], expected_flags)
                    # No scalar slot exists; the word after out[2] is a guard.
                    self.assertEqual(buffer[4], ACCUMULATOR_GUARD)
                cases += 1
        self.assertEqual(cases, 2 * len(WORDS) * len(XY_PAIRS) * 16)

    def test_scalar_rol_ror_matrix_leaves_a_unchanged(self):
        cases = 0
        for mnemonic, body in (("ROL", "2e 00 20 6b"),
                               ("ROR", "6e 00 20 6b")):
            function, summary = self.compile_host(body)
            self.assertEqual(
                summary["routines"]["leaf_c00110"]["words"], ["$7E:2000"])
            for word, (x_in, y_in), (n, v, z, c) in product(
                    WORDS, XY_PAIRS, FLAG_BITS):
                result, carry = rotated(mnemonic, word, c)
                expected_flags = (carry | (v << 6)
                                  | (((result >> 15) & 1) << 7)
                                  | ((result == 0) << 1))
                flags = incoming_flags(n, v, z, c)
                with self.subTest(op=mnemonic, word=word, xy=(x_in, y_in),
                                  n=n, v=v, z=z, c=c):
                    buffer, out = self.guarded_out(x_in, y_in, flags, word)
                    self.assertEqual(function(SCALAR_A, x_in, y_in, out),
                                     SCALAR_A)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], x_in)
                    self.assertEqual(buffer[2], y_in)
                    self.assertEqual(buffer[3], expected_flags)
                    self.assertEqual(buffer[4], result)
                cases += 1
        self.assertEqual(cases, 2 * len(WORDS) * len(XY_PAIRS) * 16)

    def test_byte_width_memory_rotate_rejected(self):
        for mnemonic, opcode in (("ROL", "2e"), ("ROR", "6e")):
            body = f"e2 20 {opcode} 00 20 c2 20 6b"
            image, graph = program(body)
            calls = CallGraph(image, graph.insns)
            with self.subTest(op=mnemonic):
                with self.assertRaisesRegex(
                        UnsupportedLeaf, "unsupported M8 operation"):
                    calls.resolve(ROUTINE)
                self.assertNotIn(ROUTINE, calls.compiled)
                self.assertIn(ROUTINE, calls.blocked)
