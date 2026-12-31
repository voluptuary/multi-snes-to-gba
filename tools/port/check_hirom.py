from unittest import TestCase

from tools.disasm.hirom import offset
from tools.emu.frontend import Emulator
from tools.port.earthbound_profile import analyze
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.native_reset import project_reset
from tools.port.reset_contracts import ROOT, verified_images


class HiROM(TestCase):
    def test_banks(self):
        for bank in range(64):
            for address in (0, 0x7fff, 0x8000, 0xffff):
                pc = bank * 65536 + address
                self.assertEqual(offset(0xc00000+pc, 0x400000), pc)
                if bank < 62:
                    self.assertEqual(offset(0x400000+pc, 0x400000), pc)
                for mirror in (0, 0x800000):
                    self.assertEqual(offset(mirror+pc, 0x400000), pc if address >= 0x8000 else None)

    def test_work_ram(self):
        for address in (0x7e0000, 0x7effff, 0x7f0000, 0x7fffff):
            self.assertIsNone(offset(address, 0x400000))

    def test_new_source_boot_does_not_inherit_breakpoints(self):
        path = str(ROOT / "build/collection/ebbr/rebuilt.sfc")
        first = Emulator(path, render=False)
        try:
            first.watch(0xef0b9e)
            self.assertEqual(first.run(32).pc, 0xef0b9e)
        finally:
            first.close()
        second = Emulator(path, render=False)
        try:
            self.assertIsNone(second.run(32))
            self.assertEqual(second.frame, 32)
        finally:
            second.close()

    def test_reset_seed_depends_on_source_and_rejects_changed_effects(self):
        image = dict(verified_images())["ebbr"]
        original = project_reset(image, analyze(image))
        changed = bytearray(image)
        changed[0x8122] ^= 1
        updated = project_reset(changed, analyze(changed))
        self.assertEqual(updated.fields, original.fields | {0x24: original.fields[0x24] ^ 1})
        self.assertNotEqual(updated.emit(), original.emit())
        for pc in (0x80c4, 0x810d, 0x8110, 0x8125, 0x8b23):
            damaged = bytearray(image)
            damaged[pc] ^= 1
            with self.subTest(pc=pc), self.assertRaises(UnsupportedLeaf):
                project_reset(damaged, analyze(damaged))

    def test_patches(self):
        images = dict(verified_images())
        self.assertEqual(set(images), {"ebbr", "ebgsb"})
        for game, image in images.items():
            with self.subTest(game=game):
                graph = analyze(image)
                self.assertEqual(graph.insns[0x8143].target, 0x8000)
                self.assertEqual(graph.insns[0x851b].mnem, "RTS")
                self.assertEqual(graph.insns[0x496db].operand, 256)
                self.assertEqual(graph.insns[0x8450].operand, 0x4218)
                self.assertEqual(graph.insns[0xab1c].operand, 0x2140)
                folder = ROOT / "build/collection" / game
                self.assertEqual((folder / "issues.txt").read_text().splitlines(), sorted(graph.issues))
                self.assertEqual((folder / "unclassified.bin").stat().st_size,
                                 len(image)-len(graph.owner))
