"""HiROM emitter rebuild tests (flat and banked) on a synthetic two-bank image."""

import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.disasm.hirom import HiROMEmitter, trace

ROOT = Path(__file__).resolve().parents[2]
LOCAL_ASAR = ROOT / "tools" / "bin" / "asar"


def find_asar():
    if LOCAL_ASAR.is_file():
        return LOCAL_ASAR
    which = shutil.which("asar")
    return Path(which) if which else None


ASAR = find_asar()


def synthetic_rom():
    """Build a synthetic two-bank HiROM image (0x20000 bytes).

    Bank 0 (offset 0x0000-0xFFFF) is traced from the explicit root at
    SNC $C00010 and contains:

    0x0000-0x000F  nonzero gap (0xA5)
    0x0010        SEP #$20 (M8)
    0x0012        LDA #$05 (M8 immediate, 2 bytes)
    0x0014        BRA -> 0x0022 (branch with a label)
    0x0016-0x0021  nonzero gap (0x5A)
    0x0022        SEP #$10 (X8)
    0x0024        LDY #$05 (X8 immediate, 2 bytes)
    0x0026        JMP abs -> 0xFFF0
    0x0029-0xFFEF  nonzero gap (0xA5)
    0xFFF0-0xFFFE  NOP
    0xFFFF        RTS (bank-end instruction: last byte of bank 0)

    Bank 1 (offset 0x10000-0x1FFFF) is an all-data bank (0x3C fill).
    """
    rom = bytearray(0x20000)
    rom[0x0000:0x0010] = bytes([0xA5]) * 0x10
    rom[0x0010:0x0012] = bytes([0xE2, 0x20])        # SEP #$20
    rom[0x0012:0x0014] = bytes([0xA9, 0x05])        # LDA #$05 (M8)
    rom[0x0014:0x0016] = bytes([0x80, 0x0C])        # BRA -> 0x0022
    rom[0x0016:0x0022] = bytes([0x5A]) * 0x0C      # gap
    rom[0x0022:0x0024] = bytes([0xE2, 0x10])        # SEP #$10
    rom[0x0024:0x0026] = bytes([0xA0, 0x05])        # LDY #$05 (X8)
    rom[0x0026:0x0029] = bytes([0x4C, 0xF0, 0xFF])  # JMP abs -> 0xFFF0
    rom[0x0029:0xFFF0] = bytes([0xA5]) * (0xFFF0 - 0x0029)
    rom[0xFFF0:0xFFFF] = bytes([0xEA]) * (0xFFFF - 0xFFF0)
    rom[0xFFFF] = 0x60                              # RTS at the bank end
    rom[0x10000:] = bytes([0x3C]) * 0x10000
    return rom


def trace_image(rom, roots=None):
    """Trace with explicit roots; defaults to the synthetic root."""
    if roots is None:
        roots = [(0xC00010, 0)]
    return trace(rom, roots, {})


def unclassified(rom, graph):
    """Ordered unclassified (gap) bytes of the image."""
    owned = graph.owner
    return bytes(rom[b] for b in range(len(rom)) if b not in owned)


class SyntheticImageTests(unittest.TestCase):
    def setUp(self):
        self.rom = synthetic_rom()
        self.graph = trace_image(self.rom)

    def test_featured_trace(self):
        graph = self.graph
        self.assertEqual(sorted(graph.issues), [])
        insns = graph.insns
        # M8 immediate load (2 bytes), branch with a traced target, X8 load.
        self.assertEqual(insns[0x0010].mnem, "SEP")
        self.assertEqual(insns[0x0010].size, 2)
        self.assertEqual(insns[0x0012].mnem, "LDA")
        self.assertEqual(insns[0x0012].size, 2)
        self.assertTrue(insns[0x0012].m)
        self.assertEqual(insns[0x0014].mnem, "BRA")
        self.assertEqual(insns[0x0014].target, 0x0022)
        self.assertIn(0x0022, insns)
        # The branch terminates the linear walk, so 0x0016 is a gap.
        self.assertNotIn(0x0016, insns)
        self.assertEqual(insns[0x0022].mnem, "SEP")
        self.assertEqual(insns[0x0024].mnem, "LDY")
        self.assertEqual(insns[0x0024].size, 2)
        self.assertTrue(insns[0x0024].x)
        # Absolute jump to a traced target.
        self.assertEqual(insns[0x0026].mnem, "JMP")
        self.assertEqual(insns[0x0026].target, 0xFFF0)
        self.assertIn(0xFFF0, insns)
        # Bank-end instruction: RTS at the last byte of bank 0.
        bank_end = insns[0xFFFF]
        self.assertEqual(bank_end.mnem, "RTS")
        self.assertEqual(bank_end.size, 1)
        self.assertEqual(0xFFFF + bank_end.size, 0x10000)
        # All-data bank: no traced instructions in bank 1.
        self.assertFalse(any(pc >= 0x10000 for pc in insns))
        # Every unclassified byte is nonzero.
        gaps = unclassified(self.rom, graph)
        self.assertTrue(gaps)
        self.assertTrue(all(byte for byte in gaps))

    def test_unclassified_stream_is_ordered(self):
        expected = (bytes([0xA5]) * 0x10
                    + bytes([0x5A]) * 0x0C
                    + bytes([0xA5]) * (0xFFF0 - 0x0029)
                    + bytes([0x3C]) * 0x10000)
        self.assertEqual(unclassified(self.rom, self.graph), expected)


@unittest.skipIf(ASAR is None, "tools/bin/asar not installed")
class HiROMEmitterRebuildTests(unittest.TestCase):
    def setUp(self):
        self.rom = synthetic_rom()
        self.graph = trace_image(self.rom)

    def test_flat_layout_rebuild_is_byte_exact(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "flat"
            folder.mkdir()
            out = HiROMEmitter(self.rom, self.graph).rebuild(
                folder, ASAR, banked=False)
            self.assertEqual(out.read_bytes(), bytes(self.rom))
            data = (folder / "data.bin").read_bytes()
            self.assertEqual(data, unclassified(self.rom, self.graph))
            source = (folder / "source.asm").read_text()
            self.assertIn("org $C00000", source)
            self.assertIn("org $C10000", source)
            # Branch with a label and absolute jump to a traced target.
            self.assertIn("BRA LC00022", source)
            self.assertIn("JMP.w LC0FFF0", source)

    def test_banked_layout_rebuild_is_byte_exact(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "banked"
            folder.mkdir()
            out = HiROMEmitter(self.rom, self.graph).rebuild(
                folder, ASAR, banked=True)
            self.assertEqual(out.read_bytes(), bytes(self.rom))
            data = (folder / "unclassified.bin").read_bytes()
            self.assertEqual(data, unclassified(self.rom, self.graph))
            main = (folder / "main.asm").read_text()
            self.assertIn('incsrc "bankC0.asm"', main)
            self.assertIn('incsrc "bankC1.asm"', main)
            bank0 = (folder / "bankC0.asm").read_text()
            self.assertIn("BRA LC00022", bank0)
            self.assertIn("JMP.w LC0FFF0", bank0)
            # All-data bank: only the org and the data incbin.
            bank1 = (folder / "bankC1.asm").read_text()
            self.assertIn("org $C10000", bank1)
            self.assertIn('incbin "unclassified.bin":', bank1)
            self.assertFalse([line for line in bank1.splitlines()
                              if line.startswith("LC")])

    def test_preexisting_longer_rebuilt_sfc_is_truncated(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "rebuilt.sfc").write_bytes(
                bytes(self.rom) + b"\x00" * 16)
            out = HiROMEmitter(self.rom, self.graph).rebuild(
                folder, ASAR, banked=False)
            self.assertEqual(out.read_bytes(), bytes(self.rom))

    def test_flat_and_banked_rebuilds_agree(self):
        with TemporaryDirectory() as tmp:
            flat = Path(tmp) / "flat"
            flat.mkdir()
            banked = Path(tmp) / "banked"
            banked.mkdir()
            flat_out = HiROMEmitter(self.rom, self.graph).rebuild(
                flat, ASAR, banked=False)
            banked_out = HiROMEmitter(self.rom, self.graph).rebuild(
                banked, ASAR, banked=True)
            self.assertEqual(flat_out.read_bytes(), banked_out.read_bytes())
            self.assertEqual(
                (flat / "data.bin").read_bytes(),
                (banked / "unclassified.bin").read_bytes())


if __name__ == "__main__":
    unittest.main()
