from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from tools.emu.frontend import Emulator
from tools.port import routine_probe
from tools.port.compile_field import map_sectors
from tools.port.earthbound_profile import analyze
from tools.port.native_calls import CallGraph
from tools.port.native_leaf import UnsupportedLeaf, decode
from tools.port.reset_contracts import verified_images


class BranchTrace(Emulator):
    widths = {0xc074e1: False, 0xc074f6: False, 0xc07510: True,
              0xc07512: False, 0xc07524: True}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.events = []
        for pc in self.widths:
            self.watch(pc)

    def run(self, frames=1):
        for _ in range(5):
            hit = super().run(frames)
            if not hit or hit.pc not in self.widths:
                return hit
            r = self.regs()
            self.events.append((hit.pc, r["m8"], r["x8"], r["db"], r["pb"]))
        raise AssertionError(f"unexpected map loop: {self.events}")


class NativeBranches(TestCase):
    def test_object_lookup_branch_widths(self):
        images = dict(verified_images())
        self.assertEqual(set(images), {"ebbr", "ebgsb"})
        for game, image in images.items():
            graph = analyze(image)
            calls = CallGraph(image, graph.insns)
            leaf = calls.scan(0xc07477)
            instructions = {pc: (op, mode, v) for pc, op, mode, v in decode(image, leaf)}
            self.assertEqual(instructions[0xc07512], ("LDA", "immm", 5))
            self.assertEqual(instructions[0xc07510], ("BRA", "rel8", 0x12))
            with self.assertRaisesRegex(UnsupportedLeaf, "C074AA.*unbound read"):
                calls.resolve(leaf.start)
            sectors = map_sectors(image)
            sector = next(i for i, entries in enumerate(sectors) if len(entries) == 1)
            x, y, kind, _ = sectors[sector][0]
            cases = [(x ^ 1, y, 255, [0xc074e1, 0xc07512, 0xc07524]),
                     (x, y ^ 1, 255, [0xc074e1, 0xc074f6, 0xc07512, 0xc07524]),
                     (x, y, kind, [0xc074e1, 0xc074f6, 0xc07510, 0xc07524])]
            emu = BranchTrace(str(routine_probe.ROOT / "build/collection" / game / "rebuilt.sfc"),
                              render=False)
            with patch.object(routine_probe, "Emulator", return_value=emu), \
                    routine_probe.source_calls(game, leaf.start, "RTL") as (_, invoke):
                for col, row, expected, path in cases:
                    a, index = sector % 32 * 32 + col, sector // 32 * 32 + row
                    with self.subTest(game=game, source=sha256(image).hexdigest(), a=a, x=index):
                        emu.events.clear()
                        result = invoke(a, index)
                        self.assertEqual(emu.events, [(pc, emu.widths[pc], False, 0x7e, 0xc0)
                                                      for pc in path])
                        self.assertEqual((result["m8"], result["a"] & 255), (True, expected))
