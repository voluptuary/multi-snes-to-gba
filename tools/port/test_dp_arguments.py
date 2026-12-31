"""Synthetic host checks for caller-word direct-page arguments.

These tests build tiny HiROM images and compile lowered routines as host C.
They do not read game images, construct a cartridge or run an emulator.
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
PARENT_FRAME, CHILD_FRAME = 16, 2
# All are in the probe's $0100..$1FEF D range and leave stack/frame headroom.
SAFE_D = (0x0180, 0x1D00, 0x1FE0)
# Includes both carry/borrow/per-sign boundaries and the zero/max words.
BOUNDARY = (0x0000, 0x0001, 0x7FFF, 0x8000, 0xFFFF)


def program(*bodies, stride=0x40):
    """Build a minimal HiROM image with an explicit JSL root at $C0:0100."""
    image = bytearray(65536)
    image[0x100:0x105] = bytes.fromhex("22 10 01 c0 6b")
    for index, body in enumerate(bodies):
        pc = 0x110 + index*stride
        data = bytes.fromhex(body)
        if len(data) > stride:
            raise AssertionError(f"body {index} exceeds synthetic stride")
        image[pc:pc+len(data)] = data
    return bytes(image), trace(image, [(0xc00100, 0)], {})


def private_frame(size: int, *, push_a: bool) -> str:
    """REP #$31; PHD; [PHA;] TDC; ADC #-size; TCD; [PLA]."""
    assert 2 <= size <= 0x80
    saved = "48 " if push_a else ""
    restored = "68 " if push_a else ""
    return f"c2 31 0b {saved}7b 69 {256-size:02x} ff 5b {restored}"


def sbc16(a: int, b: int) -> tuple[int, int, int]:
    """Independent binary SBC (SEC) result, carry and signed overflow."""
    difference = a - b
    result = difference & 0xFFFF
    carry = int(a >= b)
    signed_a = a - 0x10000 if a & 0x8000 else a
    signed_b = b - 0x10000 if b & 0x8000 else b
    signed_difference = signed_a - signed_b
    overflow = int(not -0x8000 <= signed_difference <= 0x7FFF)
    return result, carry, overflow


def child_body() -> str:
    """Private-frame child reading caller D+$0E first, then D+$00.

    The child's own frame is two bytes, so incoming D+$0E is its DP $10 and
    incoming D+$00 is its DP $02. The single absolute scalar $2000 is used as
    scratch and then holds the result; caller words are only read.
    """
    return (
        private_frame(CHILD_FRAME, push_a=True)
        + "a5 10 "          # LDA $10: caller D+$0E (reverse order first)
        + "8d 00 20 "       # STA $2000: scalar = high caller word
        + "a5 02 "          # LDA $02: caller D+$00 (reverse order second)
        + "38 "             # SEC
        + "ed 00 20 "       # SBC $2000: caller D+$00 - caller D+$0E
        + "8d 00 20 "       # STA $2000: final scalar result
        + "a2 34 12 "       # LDX #$1234
        + "a0 78 56 "       # LDY #$5678
        + "2b 6b"           # PLD; RTL
    )


def parent_body(initialization: str, child: int = CHILD) -> str:
    """Private-frame parent initializing caller words at D+$00 and D+$0E."""
    call = (f"22 {child & 0xff:02x} {(child >> 8) & 0xff:02x} "
            f"{(child >> 16) & 0xff:02x} ")
    return (
        private_frame(PARENT_FRAME, push_a=True)
        + initialization
        + call
        + "a5 0e "          # LDA $0E: keep/reuse second local after call
        + "38 "             # SEC
        + "e5 00 "          # SBC $00: second local - first local
        + "a2 57 13 "       # LDX #$1357
        + "a0 68 24 "       # LDY #$2468
        + "2b 6b"           # PLD; RTL
    )


def bad_child_body() -> str:
    """Private-frame child reading incoming D+$10, outside the 16-byte window."""
    return (
        private_frame(CHILD_FRAME, push_a=True)
        + "a5 12 "          # LDA $12 = child D+$10 = caller D+$10
        + "8d 00 20 "       # STA $2000: scalar result
        + "a2 34 12 "       # LDX #$1234
        + "a0 78 56 "       # LDY #$5678
        + "2b 6b"           # PLD; RTL
    )


class DirectPageArgumentTests(TestCase):
    def compile_host(self, image, graph, address):
        routines, summary = plan(image, graph, (address,))
        self.assertEqual(summary["excluded"], {})
        folder = Path(self.enterContext(TemporaryDirectory()))
        binary = folder / "dp-arguments.so"
        source = ("#include <stdint.h>\n"
                  + "".join(code for _, code, _ in routines.values()))
        run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
             "-x", "c", "-", "-o", binary], input=source, text=True, check=True)
        library = CDLL(str(binary))
        function = getattr(library, f"leaf_{address:06x}")
        function.argtypes = (c_uint16, c_uint16, c_uint16, POINTER(c_uint16))
        function.restype = c_uint16
        return function, summary

    def guarded_out(self, *words):
        """Place sentinel words on both sides of the bounded out[] array."""
        return (c_uint16 * (len(words)+2))(GUARD_BEFORE, *words, GUARD_AFTER)

    def assert_guards(self, buffer):
        self.assertEqual(buffer[0], GUARD_BEFORE)
        self.assertEqual(buffer[-1], GUARD_AFTER)

    def test_child_dp_arguments_layout_and_host_results(self):
        image, graph = program(child_body())
        function, summary = self.compile_host(image, graph, 0xC00110)
        row = summary["routines"]["leaf_c00110"]
        self.assertEqual(row["words"], ["$7E:2000"])
        self.assertEqual(row["caller_words"], ["D+$00", "D+$0E"])
        self.assertEqual(row["max_dp_bytes"], CHILD_FRAME)
        self.assertEqual(summary["caller_dp"], {"leaf_c00110": [0, 0x0E]})

        cases = 0
        for d in SAFE_D:
            for low in BOUNDARY:
                for high in BOUNDARY:
                    result, carry, overflow = sbc16(low, high)
                    status = carry | (overflow << 6)
                    buffer = self.guarded_out(
                        d, 0xBEEF, 0xC3, 0xDEAD, low, high,
                    )
                    out = cast(addressof(buffer)+sizeof(c_uint16), POINTER(c_uint16))
                    with self.subTest(d=d, low=low, high=high):
                        self.assertEqual(function(0x1111, 0x2222, 0x3333, out),
                                         result)
                        self.assert_guards(buffer)
                        self.assertEqual(buffer[1], 0x1234)  # X result
                        self.assertEqual(buffer[2], 0x5678)  # Y result
                        self.assertEqual(buffer[3], status)  # PLD C/V, N/Z clear
                        self.assertEqual(buffer[3] & 0x82, 0)
                        self.assertEqual(buffer[4], result)  # $7E:2000 scalar
                        self.assertEqual(buffer[5], low)     # D+$00 unchanged
                        self.assertEqual(buffer[6], high)    # D+$0E unchanged
                    cases += 1
        self.assertEqual(cases, len(SAFE_D) * len(BOUNDARY)**2)

    def test_parent_jsl_keeps_both_locals_and_exposes_only_scalar(self):
        image, graph = program(
            parent_body("85 00 86 0e "),
            child_body(),
        )
        function, summary = self.compile_host(image, graph, PARENT)
        parent = summary["routines"]["leaf_c00110"]
        child = summary["routines"]["leaf_c00150"]
        self.assertEqual(parent["words"], ["$7E:2000"])
        self.assertEqual(parent["caller_words"], [])
        self.assertEqual(parent["max_dp_bytes"], PARENT_FRAME + CHILD_FRAME)
        self.assertEqual(parent["callees"], ["$C00150"])
        self.assertEqual(child["words"], ["$7E:2000"])
        self.assertEqual(child["caller_words"], ["D+$00", "D+$0E"])
        self.assertEqual(summary["caller_dp"], {"leaf_c00150": [0, 0x0E]})
        self.assertEqual(summary["compiled_callers"], ["leaf_c00110"])

        cases = 0
        for d in SAFE_D:
            for a_word in BOUNDARY:
                for x_word in BOUNDARY:
                    child_result, _, _ = sbc16(a_word, x_word)
                    parent_result, carry, overflow = sbc16(x_word, a_word)
                    status = carry | (overflow << 6)
                    buffer = self.guarded_out(d, 0xBEEF, 0xC3, 0xDEAD)
                    out = cast(addressof(buffer)+sizeof(c_uint16), POINTER(c_uint16))
                    with self.subTest(d=d, a_word=a_word, x_word=x_word):
                        self.assertEqual(function(a_word, x_word, 0x3333, out),
                                         parent_result)
                        self.assert_guards(buffer)
                        self.assertEqual(buffer[1], 0x1357)  # parent X
                        self.assertEqual(buffer[2], 0x2468)  # parent Y
                        self.assertEqual(buffer[3], status)  # parent PLD C/V
                        self.assertEqual(buffer[3] & 0x82, 0)
                        self.assertEqual(buffer[4], child_result)  # shared scalar
                    cases += 1
        self.assertEqual(cases, len(SAFE_D) * len(BOUNDARY)**2)

    def test_partial_initialization_and_out_of_window_child_rejected(self):
        cases = {
            "only_first_word": "85 00 ",
            "only_second_word": "86 0e ",
            "branch_skips_first": "86 0e f0 02 85 00 ",
            "branch_skips_second": "85 00 f0 02 86 0e ",
        }
        for name, initialization in cases.items():
            with self.subTest(name=name):
                image, graph = program(
                    parent_body(initialization),
                    child_body(),
                )
                calls = CallGraph(image, graph.insns)
                with self.assertRaises(UnsupportedLeaf) as raised:
                    calls.resolve(PARENT)
                self.assertIn("unbound local_", str(raised.exception))
                self.assertNotIn(PARENT, calls.compiled)
                self.assertIn(PARENT, calls.blocked)

        image, graph = program(parent_body("85 00 86 0e "), bad_child_body())
        calls = CallGraph(image, graph.insns)
        with self.assertRaises(UnsupportedLeaf) as raised:
            calls.resolve(PARENT)
        messages = []
        error = raised.exception
        while error is not None:
            messages.append(str(error))
            error = error.__cause__
        self.assertTrue(any("external DP word" in message for message in messages),
                        messages)
        self.assertEqual(calls.compiled, {})
        self.assertEqual(set(calls.blocked), {PARENT, CHILD})

        fresh = CallGraph(image, graph.insns)
        self.assertEqual(fresh.discover(), {})
        self.assertEqual(set(fresh.blocked), {PARENT, CHILD})
