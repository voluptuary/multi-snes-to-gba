from struct import pack_into
from unittest import TestCase

from tools.port.check_destinations import gate_inputs, seed_flags
from tools.port.compile_field import door_records, pack_doors
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import ProbeError


class DestinationTests(TestCase):
    def setUp(self):
        self.image = bytearray(0x400000)
        pack_into("<4H", self.image, 0x3e1d8, 4, 0, 2, 6)

    def test_sorted_distinct_records_with_aliases_and_all_facings(self):
        sector = [(0, 1, 3, 0), (1, 1, 2, 0x8020), (2, 1, 2, 0x20)]
        for i in reversed(range(4)):
            offset = 16*i
            sector.append((i, 2, 2, offset))
            pack_into("<IHHHB", self.image, 0xf0000+offset, 0xc10000+i, 0x8001,
                      (i << 14) | 1279, 1023, i+1)
        records = door_records(self.image, [sector])
        self.assertEqual(records, [
            (0xc10000, 0, 0x8001, 8192, 10232, 4, 1),
            (0xc10001, 16, 0x8001, 8192, 10232, 0, 2),
            (0xc10002, 32, 0x8001, 8184, 10232, 2, 3),
            (0xc10003, 48, 0x8001, 8192, 10232, 6, 4),
        ])

    def test_malformed_or_missing_records_are_blockers(self):
        with self.assertRaises(UnsupportedLeaf):
            door_records(self.image, [[]])
        for script, gate, row, column in ((0xbfffff, 0, 0, 0), (0x1cf0000, 0, 0, 0),
                                          (0, 0x8000, 0, 0), (0, 0, 1280, 0), (0, 0, 0, 1024)):
            pack_into("<IHHHB", self.image, 0xf0010, script, gate, row, column, 7)
            with self.subTest(script=script, gate=gate, row=row, column=column):
                with self.assertRaisesRegex(UnsupportedLeaf, "CF:0010"):
                    door_records(self.image, [[(0, 0, 2, 16)]])

    def test_packed_effects_reuse_and_boundary(self):
        records = [(0xc00000+i, i, 0, 8192, 10232, 2, 7) for i in range(1024)]
        records.append((0xc00000, 2000, 0, 8, 16, 2, 7))
        keys, effects = pack_doors(records)
        self.assertEqual(len(effects), 1024)
        self.assertEqual(keys[-1], (2000, 1, 2))
        for i, (offset, x, y) in enumerate(keys[:-1]):
            self.assertEqual((offset, x % 2048, y % 2048), (i, 1024, 1279))
            self.assertEqual(effects[x//2048 + 32*(y//2048)], (0xc00000+i, 0, 2, 7))
        with self.assertRaisesRegex(UnsupportedLeaf, "unrepresentable"):
            pack_doors(records + [(0xf00000, 2001, 0, 0, 0, 2, 7)])

    def test_split_flag_bank_and_door_00a8_regression(self):
        for flag in (1024, 1025, 1156, 2280):
            index = (flag-1)//8
            bit = 1 << ((flag-1) % 8)
            flags = list(gate_inputs(flag))[1]
            self.assertEqual(flags, bytes(index)+bytes([bit]))
            for game in ("ebbr", "ebgsb"):
                ram = bytearray([0x55])*65536
                seed_flags(game, ram, flags)
                split = game == "ebbr" and flag > 1024
                self.assertEqual(ram[0x9c08+index], 0x55 if split else bit)
                self.assertEqual(ram[0xb580+index], bit if split else 0x55)
        with self.assertRaises(ProbeError):
            seed_flags("ebbr", bytearray(65536), bytes(286))
