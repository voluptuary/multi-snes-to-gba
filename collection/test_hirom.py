"""Fast address, header and assembly checks, independent of the GBA emulator."""
from pathlib import Path
import unittest
from zlib import crc32

from .disasm import GAMES, offset, trace


class HiROM(unittest.TestCase):
    def test_banks(self):
        for bank in range(64):
            for address in (0, 0x7fff, 0x8000, 0xffff):
                p = bank * 65536 + address
                self.assertEqual(offset(0xc00000+p), p)
                if bank < 62:
                    self.assertEqual(offset(0x400000+p), p)
                for mirror in (0, 0x800000):
                    self.assertEqual(offset(mirror+p), p if address>=0x8000 else None)

    def test_work_ram(self):
        for address in (0x7e0000, 0x7effff, 0x7f0000, 0x7fffff):
            self.assertIsNone(offset(address))

    def test_patches(self):
        for game, filename in GAMES.items():
            with self.subTest(game=game):
                image = Path("build", filename).read_bytes()
                self.assertEqual(crc32(image), {"ebbr":0x51bc901b, "ebgsb":0xf096a9ad}[game])
                self.assertEqual(image, Path("build/collection", game, "rebuilt.sfc").read_bytes())
                self.assertEqual(image[0xffd5], 0x31)
                t = trace(image)
                self.assertEqual(t.insns[0x8143].target, 0x8000)
                self.assertEqual(t.insns[0x851b].mnem, "RTS")
                self.assertEqual(t.insns[0x96db+4*65536].operand, 256)
                self.assertEqual(t.insns[0x8450].operand, 0x4218)
                self.assertEqual(t.insns[0xab1c].operand, 0x2140)


if __name__ == "__main__":
    unittest.main()
