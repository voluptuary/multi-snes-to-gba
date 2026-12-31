"""ROM-free ReturnWidths.summary boundary checks.

Synthetic 64 KiB images at canonical $C0 addresses. These tests cover
refusal and ambiguity in the bounded return-width analysis only: no
game images, emulator, ARM toolchain or compiler are used.

State masks: bit 0x20 marks a possible 8-bit accumulator (M8),
bit 0x10 marks a possible 8-bit index (X8). ``ALL`` is the set of
all four possible ``P & $30`` values.
"""
import unittest

from tools.disasm.hirom import offset as hirom_offset
from tools.disasm.return_widths import ALL, ReturnWidths

NOP = 0xEA
REP = 0xC2
LDA_IMM = 0xA9
LDA_ABS = 0xAD
JSR_ABS = 0x20
JMP_IND = 0x6C
JSR_IND = 0xFC
JML_IND = 0xDC
BRA = 0x80
XCE = 0xFB
RTS = 0x60
RTL = 0x6B


def addr(pc):
    """Canonical $C0 address for synthetic image offset ``pc``."""
    return 0xC00000 | pc


def image():
    """A synthetic 64 KiB image."""
    return bytearray(0x10000)


def place(img, pc, data):
    img[pc:pc + len(data)] = bytes(data)


def jsr_abs(target):
    # JSR abs takes a 2-byte low address; the bank comes from the caller.
    return bytes([JSR_ABS]) + (target & 0xFFFF).to_bytes(2, "little")


def jmp_indirect():
    return bytes([JMP_IND, 0x00, 0x00])


def jsr_indirect():
    return bytes([JSR_IND, 0x00, 0x00])


def jml_indirect():
    return bytes([JML_IND, 0x00, 0x00])


def summary(img, target, ret, incoming=ALL):
    return ReturnWidths(img, hirom_offset, {}).summary(target, ret, incoming)


def neutral_target():
    """A target whose only instruction sequence is NOP; RTS."""
    img = image()
    place(img, 0x100, [NOP])
    place(img, 0x101, [RTS])
    return img


class IncomingMaskTests(unittest.TestCase):
    def test_each_possible_p_mask_is_preserved(self):
        for value in (0x00, 0x10, 0x20, 0x30):
            with self.subTest(mask=value):
                img = neutral_target()
                result = summary(img, addr(0x100), "RTS", frozenset({value}))
                self.assertEqual(result, frozenset({value}))

    def test_full_incoming_set_is_preserved(self):
        img = neutral_target()
        result = summary(img, addr(0x100), "RTS", ALL)
        self.assertEqual(result, ALL)


class RefusalTests(unittest.TestCase):
    def test_indirect_jump_is_refused(self):
        for build in (jmp_indirect, jsr_indirect, jml_indirect):
            with self.subTest(build=build.__name__):
                img = image()
                place(img, 0x100, list(build()))
                self.assertEqual(summary(img, addr(0x100), "RTS"), ALL)

    def test_xce_is_refused(self):
        img = image()
        place(img, 0x100, [XCE])
        self.assertEqual(summary(img, addr(0x100), "RTS"), ALL)

    def test_wrong_return_kind_is_refused(self):
        img = image()
        place(img, 0x100, [NOP])
        place(img, 0x101, [RTL])
        self.assertEqual(summary(img, addr(0x100), "RTS"), ALL)
        img = image()
        place(img, 0x100, [NOP])
        place(img, 0x101, [RTS])
        self.assertEqual(summary(img, addr(0x100), "RTL"), ALL)

    def test_immediate_of_unknown_width_is_refused(self):
        # The LDA immediate is reached with M16 and M8 states.
        img = image()
        place(img, 0x100, [LDA_IMM, 0x05])
        place(img, 0x102, [RTS])
        result = summary(img, addr(0x100), "RTS", frozenset({0x00, 0x20}))
        self.assertEqual(result, ALL)

    def test_branch_into_operand_is_refused(self):
        # The BRA lands on $C0:0401, an operand byte of the LDA abs at
        # $C0:0400, so the operand bytes decode as garbage and no
        # matching return is reached.
        img = image()
        place(img, 0x400, [LDA_ABS, 0xEA, 0xC0])
        place(img, 0x403, [BRA, 0xFC])  # BRA -4 -> $C0:0401
        result = summary(img, addr(0x403), "RTS", ALL)
        self.assertEqual(result, ALL)

    def test_unresolved_recursive_cycle_is_refused(self):
        # Self recursion.
        img = image()
        place(img, 0x100, list(jsr_abs(addr(0x100))))
        self.assertEqual(summary(img, addr(0x100), "RTS", ALL), ALL)
        # Mutual recursion.
        img = image()
        place(img, 0x100, list(jsr_abs(addr(0x200))))
        place(img, 0x200, list(jsr_abs(addr(0x100))))
        self.assertEqual(summary(img, addr(0x100), "RTS", ALL), ALL)
        # A cycle reached through a call from outside: $C0:0100 ->
        # $C0:0200 -> $C0:0300 -> $C0:0200, with no return anywhere.
        img = image()
        place(img, 0x100, list(jsr_abs(addr(0x200))))
        place(img, 0x200, list(jsr_abs(addr(0x300))))
        place(img, 0x300, list(jsr_abs(addr(0x200))))
        self.assertEqual(summary(img, addr(0x100), "RTS", ALL), ALL)

    def test_straight_line_body_beyond_limit_is_refused(self):
        img = image()
        place(img, 0x100, [NOP] * 1100)
        place(img, 0x100 + 1100, [RTS])
        result = summary(img, addr(0x100), "RTS", ALL)
        self.assertEqual(result, ALL)


class PositiveControls(unittest.TestCase):
    def test_matching_return_kind_is_preserved(self):
        img = neutral_target()
        result = summary(img, addr(0x100), "RTS", frozenset({0x30}))
        self.assertEqual(result, frozenset({0x30}))

    def test_branch_to_instruction_start_is_allowed(self):
        img = image()
        place(img, 0x401, [NOP])
        place(img, 0x402, [RTS])
        place(img, 0x403, [BRA, 0xFC])  # BRA -4 -> $C0:0401
        result = summary(img, addr(0x403), "RTS", frozenset({0x30}))
        self.assertEqual(result, frozenset({0x30}))

    def test_resolved_call_is_allowed(self):
        img = image()
        place(img, 0x200, [NOP])
        place(img, 0x201, [RTS])
        place(img, 0x100, list(jsr_abs(addr(0x200))) + [NOP, RTS])
        result = summary(img, addr(0x100), "RTS", frozenset({0x30}))
        self.assertEqual(result, frozenset({0x30}))

    def test_rep_after_call_to_opaque_target_establishes_both_bits(self):
        # The call target is opaque (it only contains XCE), so the
        # call loses the M/X facts; REP #$30 after the call
        # establishes both 16-bit bits again, so the following
        # LDA immediate has a uniform 2-byte width.
        img = image()
        place(img, 0x800, [XCE])
        place(img, 0x100, list(jsr_abs(addr(0x800))) + [REP, 0x30]
              + [LDA_IMM, 0x05, 0x00, RTS])
        result = summary(img, addr(0x100), "RTS", ALL)
        self.assertEqual(result, frozenset({0x00}))
        # Control: without the REP #$30 the immediate after the
        # opaque call is ambiguous.
        img = image()
        place(img, 0x800, [XCE])
        place(img, 0x100, list(jsr_abs(addr(0x800))) + [LDA_IMM, 0x05, 0x00, RTS])
        result = summary(img, addr(0x100), "RTS", ALL)
        self.assertEqual(result, ALL)

    def test_paired_return_common_m_bit_only(self):
        img = neutral_target()
        # Only the M8 bit is common to the two possible exit states.
        result = summary(img, addr(0x100), "RTS", frozenset({0x20, 0x30}))
        self.assertEqual(result, frozenset({0x20, 0x30}))
        for state in result:
            self.assertTrue(state & 0x20)
        self.assertFalse(all(state & 0x10 for state in result))
        control = summary(img, addr(0x100), "RTS", frozenset({0x30}))
        self.assertEqual(control, frozenset({0x30}))


class CacheKeyTests(unittest.TestCase):
    def setUp(self):
        self.img = neutral_target()
        self.target = addr(0x100)

    def test_cache_distinguishes_return_kind(self):
        result = summary(self.img, self.target, "RTS", frozenset({0x30}))
        self.assertEqual(result, frozenset({0x30}))
        wrong = summary(self.img, self.target, "RTL", frozenset({0x30}))
        self.assertEqual(wrong, ALL)

    def test_cache_distinguishes_incoming_masks(self):
        for value in (0x00, 0x10, 0x20, 0x30):
            with self.subTest(mask=value):
                result = summary(self.img, self.target, "RTS", frozenset({value}))
                self.assertEqual(result, frozenset({value}))
        result = summary(self.img, self.target, "RTS", ALL)
        self.assertEqual(result, ALL)

    def test_cache_key_includes_incoming(self):
        rw = ReturnWidths(self.img, hirom_offset, {})
        first = rw.summary(self.target, "RTS", frozenset({0x30}))
        second = rw.summary(self.target, "RTS", frozenset({0x20}))
        self.assertEqual(first, frozenset({0x30}))
        self.assertEqual(second, frozenset({0x20}))
        self.assertIsNot(first, second)

    def test_cache_reuses_identical_key(self):
        rw = ReturnWidths(self.img, hirom_offset, {})
        first = rw.summary(self.target, "RTS", frozenset({0x30}))
        second = rw.summary(self.target, "RTS", frozenset({0x30}))
        self.assertIs(first, second)

    def test_cache_distinguishes_rtl_target(self):
        img = image()
        place(img, 0x100, [NOP])
        place(img, 0x101, [RTL])
        target = addr(0x100)
        ok = summary(img, target, "RTL", frozenset({0x30}))
        self.assertEqual(ok, frozenset({0x30}))
        wrong = summary(img, target, "RTS")
        self.assertEqual(wrong, ALL)


if __name__ == "__main__":
    unittest.main()
