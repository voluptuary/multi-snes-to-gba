from unittest import TestCase

from tools.disasm.hirom import offset
from tools.port.earthbound_profile import analyze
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
