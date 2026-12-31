"""ROM-free HiROM frontend trace tests.

Synthetic images with explicit ``trace`` roots; no game inputs,
emulators or ARM tools are used.
"""

import unittest

from tools.disasm.hirom import trace
from tools.port import earthbound_profile


def hirom_root(pc, flags=0):
    """Explicit trace root: SNC address for ROM offset ``pc``."""
    return (0xc00000 | pc, flags)


def trace_roots(image, roots, returns16=None):
    """trace() wrapper; the profile mask defaults to none."""
    return trace(image, roots, returns16 or {})


def place(image, pc, data):
    image[pc:pc + len(data)] = data
    return image


def insn_at(graph, pc):
    return graph.insns[pc]


class HiromTraceTests(unittest.TestCase):
    def test_sep_sets_m8_width(self):
        # SEP #$20 sets M8, so LDA #$05 takes one operand byte.
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xE2, 0x20]))
        place(image, 0x102, bytes([0xA9, 0x05]))
        place(image, 0x104, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        lda = insn_at(graph, 0x102)
        self.assertTrue(lda.m)
        self.assertEqual(2, lda.size)

    def test_sep_sets_x8_width(self):
        # SEP #$10 sets X8, so LDY #$05 takes one operand byte.
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xE2, 0x10]))
        place(image, 0x102, bytes([0xA0, 0x05]))
        place(image, 0x104, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        ldy = insn_at(graph, 0x102)
        self.assertTrue(ldy.x)
        self.assertEqual(2, ldy.size)

    def test_rep_restores_16_bit_widths(self):
        # SEP #$10 then REP #$30 clears X8, so LDY #$05 takes two operand bytes.
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xE2, 0x10, 0xC2, 0x30]))
        place(image, 0x104, bytes([0xA0, 0x05, 0x00]))
        place(image, 0x107, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        ldy = insn_at(graph, 0x104)
        self.assertFalse(ldy.x)
        self.assertEqual(3, ldy.size)

    def test_php_plp_restores_cleared_flags(self):
        # PHP pushes the M16/X16 flags, SEP #$10 sets X8, PLP restores X16.
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0x08]))
        place(image, 0x101, bytes([0xE2, 0x10]))
        place(image, 0x103, bytes([0x28]))
        place(image, 0x104, bytes([0xA0, 0x05, 0x00]))
        place(image, 0x107, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        ldy = insn_at(graph, 0x104)
        self.assertFalse(ldy.x)
        self.assertEqual(3, ldy.size)

    def test_php_plp_preserves_set_flags(self):
        # SEP #$10 sets X8, PHP pushes it, PLP restores X8.
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xE2, 0x10]))
        place(image, 0x102, bytes([0x08]))
        place(image, 0x103, bytes([0x28]))
        place(image, 0x104, bytes([0xA0, 0x05]))
        place(image, 0x106, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        ldy = insn_at(graph, 0x104)
        self.assertTrue(ldy.x)
        self.assertEqual(2, ldy.size)

    def test_plp_without_pushed_flags(self):
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0x28, 0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        self.assertIn("C00100 unknown restored flags", graph.issues)

    def test_jsl_applies_profile_return_mask(self):
        returns16 = earthbound_profile.RETURNS16
        target = 0xC085B7
        self.assertIn(target, returns16)
        self.assertEqual(0x30, returns16[target])
        image = bytearray(0x10000)
        callee_pc = target & 0x3FFFFF
        # JSL $C085B7 (opcode + 3-byte absl operand).
        place(image, 0x100, bytes([0x22]) + target.to_bytes(3, "little"))
        # Callee entered with the caller's M8/X8, so its LDA #$05 is 1 byte.
        place(image, callee_pc, bytes([0xA9, 0x05]))
        place(image, callee_pc + 2, bytes([0x60]))
        # Caller resumes after the JSL with the masked (M16/X16) widths.
        place(image, 0x104, bytes([0xA9, 0x05, 0x00]))
        place(image, 0x107, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0x30)], returns16)
        callee_lda = insn_at(graph, callee_pc)
        self.assertTrue(callee_lda.m)
        self.assertTrue(callee_lda.x)
        self.assertEqual(2, callee_lda.size)
        caller_lda = insn_at(graph, 0x104)
        self.assertFalse(caller_lda.m)
        self.assertFalse(caller_lda.x)
        self.assertEqual(3, caller_lda.size)
        # Without the profile mask the caller would keep its 16/16 entry widths.
        plain = trace_roots(image, [hirom_root(0x100, 0x30)], {})
        plain_caller_lda = insn_at(plain, 0x104)
        self.assertTrue(plain_caller_lda.m)
        self.assertTrue(plain_caller_lda.x)
        self.assertEqual(2, plain_caller_lda.size)

    def test_indirect_jumps_are_reported(self):
        for opcode, mnemonic in ((0x6C, "JMP"), (0x7C, "JMP"), (0xDC, "JML")):
            with self.subTest(opcode=hex(opcode)):
                image = bytearray(0x10000)
                place(image, 0x100, bytes([opcode, 0x00, 0x00]))
                graph = trace_roots(image, [hirom_root(0x100, 0)])
                self.assertIn(f"C00100 indirect {mnemonic}", graph.issues)
                self.assertIsNone(graph.insns[0x100].target)

    def test_root_outside_cartridge(self):
        image = bytearray(0x10000)
        graph = trace_roots(image, [(0xC10000, 0)])
        self.assertEqual({"C10000 outside cartridge"}, graph.issues)

    def test_jump_target_outside_cartridge(self):
        image = bytearray(0x1000)
        place(image, 0x100, bytes([0x4C, 0x00, 0x20]))  # JMP abs, v=0x2000
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        self.assertIn("C02000 outside cartridge", graph.issues)

    def test_second_root_inside_instruction_span(self):
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xA9, 0x60, 0x00]))  # LDA immm, M16 -> size 3
        place(image, 0x103, bytes([0x60]))  # RTS after the fall-through
        graph = trace_roots(image, [hirom_root(0x100, 0), hirom_root(0x101, 0)])
        self.assertIn("C00101 overlapping instructions", graph.issues)

    def test_branch_into_instruction_operand(self):
        image = bytearray(0x10000)
        place(image, 0x1F0, bytes([0xA9, 0x05]))  # LDA #$05, M8 -> size 2
        place(image, 0x1F2, bytes([0x60]))
        place(image, 0x200, bytes([0x80, 0xEF]))  # BRA -17 -> target 0x1F1
        graph = trace_roots(image, [hirom_root(0x1F0, 0x20), hirom_root(0x200, 0)])
        self.assertIn("C001F1 overlapping instructions", graph.issues)

    def test_conflicting_immediate_widths(self):
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xA9]))  # LDA immm; first visit M16 -> size 3
        place(image, 0x103, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0), hirom_root(0x100, 0x20)])
        self.assertIn("C00100 ambiguous immediate width", graph.issues)

    def test_conflicting_x_immediate_widths(self):
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xA0]))  # LDY immx; first visit X16 -> size 3
        place(image, 0x103, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0), hirom_root(0x100, 0x10)])
        self.assertIn("C00100 ambiguous immediate width", graph.issues)

    def test_same_pc_same_widths_not_ambiguous(self):
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xA9]))
        place(image, 0x103, bytes([0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0), hirom_root(0x100, 0)])
        self.assertNotIn("ambiguous immediate width", graph.issues)

    def test_byte_ownership(self):
        image = bytearray(0x10000)
        place(image, 0x100, bytes([0xE2, 0x20, 0xA9, 0x05, 0x60]))
        graph = trace_roots(image, [hirom_root(0x100, 0)])
        self.assertEqual(
            {0x100: 0x100, 0x101: 0x100, 0x102: 0x102, 0x103: 0x102, 0x104: 0x104},
            dict(graph.owner),
        )
        for pc, ins in graph.insns.items():
            for byte in range(pc, pc + ins.size):
                self.assertEqual(pc, graph.owner[byte])


class AnalyzeRejectionTests(unittest.TestCase):
    def test_wrong_size_rejected(self):
        with self.assertRaisesRegex(ValueError, "expected a 3 or 4 MiB"):
            earthbound_profile.analyze(bytearray(0x1000))

    def test_wrong_reset_vector_rejected(self):
        image = bytearray(0x400000)
        image[0xFFD5] = 0x31
        image[0xFFFC:0xFFFE] = b"\x41\x82"
        with self.assertRaisesRegex(ValueError, "incompatible"):
            earthbound_profile.analyze(image)

    def test_wrong_reset_bytes_rejected(self):
        image = bytearray(0x400000)
        image[0xFFD5] = 0x31
        image[0xFFFC:0xFFFE] = b"\x41\x81"
        image[0x8141:0x8147] = bytes.fromhex("18 fb 5c 00 80 c0")
        with self.assertRaisesRegex(ValueError, "incompatible"):
            earthbound_profile.analyze(image)

    def test_wrong_init_sha_rejected(self):
        image = bytearray(0x400000)
        image[0xFFD5] = 0x31
        image[0xFFFC:0xFFFE] = b"\x41\x81"
        image[0x8141:0x8147] = bytes.fromhex("18 fb 5c 00 80 c0")
        image[0x8000] ^= 0xFF
        with self.assertRaisesRegex(ValueError, "incompatible"):
            earthbound_profile.analyze(image)


if __name__ == "__main__":
    unittest.main()
