"""Synthetic host checks for the cross-call private-frame ABI.

These tests build tiny HiROM images and compile the lowered routines as host
C. They do not read game images, construct a cartridge or run an emulator.
"""
from ctypes import CDLL, POINTER, addressof, c_uint16, cast, sizeof
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.disasm.hirom import trace
from tools.port.native_calls import CallGraph
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.snes_to_gba import plan


GUARD_BEFORE, GUARD_AFTER = 0xA55A, 0x5AA5
PARENT, CHILD = 0xC00110, 0xC00150
PARENT_FRAME, CHILD_FRAME = 4, 2
# All are in the probe's $0100..$1FEF D range, leave at least $100 bytes of
# frame headroom, and are nonzero below $8000 so PLD sets N=Z=0.
SAFE_D = (0x0180, 0x1D00, 0x1FE0)
PARENT_WORDS = (0x0001, 0x7FFF, 0xFFFF)


def program(*bodies, stride=0x40):
    """Build a minimal HiROM image with an explicit JSL root at $C0:0100."""
    image = bytearray(65536)
    image[0x100:0x105] = bytes.fromhex("22 10 01 c0 6b")
    for index, body in enumerate(bodies):
        pc = 0x110 + index*stride
        data = bytes.fromhex(body)
        image[pc:pc+len(data)] = data
    return bytes(image), trace(image, [(0xc00100, 0)], {})


def private_frame(size: int, *, push_a: bool) -> str:
    """REP #$31; PHD; [PHA;] TDC; ADC #-size; TCD; [PLA]."""
    assert 2 <= size <= 0x80
    saved = "48 " if push_a else ""
    restored = "68 " if push_a else ""
    return f"c2 31 0b {saved}7b 69 {256-size:02x} ff 5b {restored}"


def adc16(a: int, b: int, carry: int) -> tuple[int, int, int]:
    """Independent 16-bit binary ADC result, carry and signed overflow."""
    total = a + b + carry
    result = total & 0xFFFF
    signed_a = a - 0x10000 if a & 0x8000 else a
    signed_b = b - 0x10000 if b & 0x8000 else b
    signed_total = signed_a + signed_b + carry
    overflow = int(not -0x8000 <= signed_total <= 0x7FFF)
    return result, total >> 16, overflow


def child_body() -> str:
    """No-PHA private frame returning its actual incoming D.

    Its setup leaves A = incoming D - 2. Adding the child allocation back,
    storing the child private word and shared scalar $2002, then updating
    the parent-seeded shared scalar $2000 exercises both calls and both
    private frames. X/Y are set distinctly so register transfer is visible.
    """
    return (
        private_frame(CHILD_FRAME, push_a=False)
        + "18 "          # CLC
        + "69 02 00 "    # ADC #$0002: recover incoming D
        + "85 00 "       # STA $00: child private word = incoming D
        + "8d 02 20 "    # STA $2002: shared scalar = incoming D
        + "ad 00 20 "    # LDA $2000: parent-seeded shared scalar
        + "18 "          # CLC
        + "69 01 00 "    # ADC #$0001: update shared scalar
        + "8d 00 20 "    # STA $2000: shared scalar store
        + "a5 00 "       # LDA $00: reload child private word
        + "a2 34 12 "    # LDX #$1234
        + "a0 78 56 "    # LDY #$5678
        + "2b 6b"        # PLD; RTL
    )


class CallABITests(TestCase):
    def compile_host(self, image, graph):
        routines, summary = plan(image, graph, (PARENT,))
        self.assertEqual(summary["excluded"], {})
        folder = Path(self.enterContext(TemporaryDirectory()))
        binary = folder / "call-abi.so"
        source = "#include <stdint.h>\n"+"".join(code for _, code, _ in routines.values())
        run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
             "-x", "c", "-", "-o", binary], input=source, text=True, check=True)
        library = CDLL(str(binary))
        function = library.leaf_c00110
        function.argtypes = (c_uint16, c_uint16, c_uint16, POINTER(c_uint16))
        function.restype = c_uint16
        return function, summary

    def guarded_out(self, *words):
        """Place sentinel words on both sides of the bounded out[] array."""
        return (c_uint16 * (len(words)+2))(GUARD_BEFORE, *words, GUARD_AFTER)

    def assert_guards(self, buffer):
        self.assertEqual(buffer[0], GUARD_BEFORE)
        self.assertEqual(buffer[-1], GUARD_AFTER)

    def test_private_frame_cross_call_reuses_word_and_uses_child_incoming_d(self):
        parent = (
            private_frame(PARENT_FRAME, push_a=True)
            + "85 00 "          # STA $00: parent private word = input A
            + "8d 00 20 "       # STA $2000: parent-seeded shared scalar
            + "22 50 01 c0 "    # JSL $C00150: no-PHA child private frame
            + "8d 04 20 "       # STA $2004: save child return A
            + "65 00 "          # ADC $00: reuse parent word + child carry
            + "8d 06 20 "       # STA $2006: save combined result
            + "2b 6b"           # PLD; RTL
        )
        image, graph = program(parent, child_body())
        function, summary = self.compile_host(image, graph)
        self.assertEqual(summary["routines"]["leaf_c00110"]["max_dp_bytes"],
                         PARENT_FRAME + CHILD_FRAME)
        self.assertEqual(summary["routines"]["leaf_c00110"]["words"],
                         ["$7E:2000", "$7E:2002", "$7E:2004", "$7E:2006"])
        self.assertEqual(summary["routines"]["leaf_c00150"]["max_dp_bytes"], CHILD_FRAME)

        cases = 0
        for d in SAFE_D:
            for parent_word in PARENT_WORDS:
                child_incoming_d = (d - PARENT_FRAME) & 0xFFFF
                updated_2000, child_carry, _ = adc16(parent_word, 1, 0)
                result, parent_carry, parent_overflow = adc16(
                    child_incoming_d, parent_word, child_carry)
                # Child PLD preserves C/V; parent ADC replaces them with its
                # own result. N/Z are clear from the restored safe D values.
                expected_status = parent_carry | (parent_overflow << 6)
                buffer = self.guarded_out(
                    d, 0xBEEF, 0xC3,
                    parent_word ^ 0x5A5A, 0x1111, 0x2222, 0x3333,
                )
                out = cast(addressof(buffer)+sizeof(c_uint16), POINTER(c_uint16))
                with self.subTest(d=d, parent_word=parent_word):
                    self.assertEqual(function(parent_word, 0x2222, 0x3333, out), result)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], 0x1234)  # child X result
                    self.assertEqual(buffer[2], 0x5678)  # child Y result
                    self.assertEqual(buffer[3] & 0xC3, expected_status)
                    self.assertEqual(buffer[3], expected_status)
                    self.assertEqual(buffer[3] & 0x82, 0)  # PLD clears N/Z
                    self.assertEqual(buffer[4], updated_2000)  # $2000
                    self.assertEqual(buffer[5], child_incoming_d)  # $2002
                    self.assertEqual(buffer[6], child_incoming_d)  # $2004
                    self.assertEqual(buffer[7], result)  # $2006
                cases += 1
        self.assertEqual(cases, len(SAFE_D) * len(PARENT_WORDS))

    def test_child_and_parent_pld_flags_propagate(self):
        # Reuse the parent word with LDA (which preserves C/V) instead of
        # ADC, so both PLDs are checked against the child's exact C/V.
        parent = (
            private_frame(PARENT_FRAME, push_a=True)
            + "85 00 "          # STA $00: parent private word = input A
            + "8d 00 20 "       # STA $2000: parent-seeded shared scalar
            + "22 50 01 c0 "    # JSL $C00150: no-PHA child private frame
            + "8d 04 20 "       # STA $2004: save child return A
            + "a5 00 "          # LDA $00: reuse parent word, keep child C/V
            + "2b 6b"           # PLD; RTL
        )
        image, graph = program(parent, child_body())
        function, _ = self.compile_host(image, graph)

        for d in SAFE_D:
            for parent_word in PARENT_WORDS:
                child_incoming_d = (d - PARENT_FRAME) & 0xFFFF
                updated_2000, child_carry, child_overflow = adc16(parent_word, 1, 0)
                expected_status = child_carry | (child_overflow << 6)
                buffer = self.guarded_out(
                    d, 0xBEEF, 0xC3, 0x1111, 0x2222, 0x3333)
                out = cast(addressof(buffer)+sizeof(c_uint16), POINTER(c_uint16))
                with self.subTest(d=d, parent_word=parent_word):
                    self.assertEqual(function(parent_word, 0x2222, 0x3333, out),
                                     parent_word)
                    self.assert_guards(buffer)
                    self.assertEqual(buffer[1], 0x1234)
                    self.assertEqual(buffer[2], 0x5678)
                    self.assertEqual(buffer[3] & 0xC3, expected_status)
                    self.assertEqual(buffer[3] & 0x82, 0)  # child and parent PLD
                    self.assertEqual(buffer[4], updated_2000)
                    self.assertEqual(buffer[5], child_incoming_d)
                    self.assertEqual(buffer[6], child_incoming_d)

    def test_two_node_recursive_graph_rejected(self):
        image, graph = program("22 50 01 c0 6b", "22 10 01 c0 6b")
        calls = CallGraph(image, graph.insns)
        with self.assertRaises(UnsupportedLeaf) as raised:
            calls.resolve(PARENT)
        messages = []
        error = raised.exception
        while error is not None:
            messages.append(str(error))
            error = error.__cause__
        self.assertTrue(any("recursive call" in message for message in messages), messages)
        self.assertEqual(calls.compiled, {})
        self.assertEqual(set(calls.blocked), {PARENT, CHILD})

        fresh = CallGraph(image, graph.insns)
        self.assertEqual(fresh.discover(), {})
        self.assertEqual(set(fresh.blocked), {PARENT, CHILD})
