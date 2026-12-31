from unittest import TestCase

from tools.disasm.hirom import trace
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.native_transfer import discover_transfers, lower_transfer, save_bindings
from tools.port.snes_to_gba import plan


COPY = bytes.fromhex("a8 e2 20 80 04 b7 12 97 0e 88 10 f9 c2 30 6b")
FILL = bytes.fromhex("e2 20 9b 88 30 04 97 0e 80 f9 c2 30 6b")


def program():
    image = bytearray(65536)
    root = bytes.fromhex("22 ed 8e c0 e2 20 22 15 8f c0 6b")
    image[0x100:0x100+len(root)] = root
    image[0x8eed:0x8efc] = COPY
    image[0x8f15:0x8f22] = FILL
    return image


class TransferTests(TestCase):
    def test_pointer_abi_targets_count_once_and_satisfy_require(self):
        image = program()
        graph = trace(image, [(0xc00100, 0)], {})
        scalar, report = plan(image, graph, [0xc08eed, 0xc08f15])
        self.assertEqual(scalar, {})
        self.assertEqual(report["compiled_bytes"], len(COPY)+len(FILL))
        self.assertEqual(report["sites_with_native_target"], 2)
        self.assertEqual(report["blocked_calls"], [])
        self.assertEqual(report["missing_required"], {})
        self.assertEqual(report["transfers"]["$C08EED"]["source_dp"], 18)
        self.assertEqual(report["transfers"]["$C08F15"]["m"], 8)

    def test_save_contract_consumes_every_bit(self):
        image = program()
        graph = trace(image, [(0xc00100, 0)], {})
        save_bindings(discover_transfers(image, graph))
        for start, data in ((0x8eed, COPY), (0x8f15, FILL)):
            for i in range(len(data)*8):
                changed = image.copy()
                changed[start+i//8] ^= 1 << (i % 8)
                with self.subTest(pc=start, bit=i), self.assertRaises(UnsupportedLeaf):
                    save_bindings(discover_transfers(changed, graph))

    def test_relocated_loop_rebinds_disjoint_pointers(self):
        image = program()
        image[0x800:0x800+len(COPY)] = COPY
        image[0x806] = 0x40
        image[0x808] = 0x44
        row = lower_transfer(image, 0xc00800, False)
        self.assertEqual((row.source, row.destination), (0x40, 0x44))
        for bad in (0x3e, 0x40, 0x42, 0xfe, 0xff):
            image[0x808] = bad
            with self.assertRaises(UnsupportedLeaf):
                lower_transfer(image, 0xc00800, False)

    def test_mixed_and_narrow_index_callers_are_not_bound(self):
        image = program()
        image[0x200:0x205] = bytes.fromhex("22 ed 8e c0 6b")
        for flags in (0x10, 0x20, 0x30):
            graph = trace(image, [(0xc00100, 0), (0xc00200, flags)], {})
            self.assertNotIn(0xc08eed, discover_transfers(image, graph))
        graph = trace(image, [(0xc00200, 0x10)], {})
        self.assertFalse(discover_transfers(image, graph))
