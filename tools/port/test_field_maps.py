"""ROM-free regression checks for the map-object converter."""
from struct import pack_into
import unittest

from tools.port.compile_field import SECTORS, map_sectors, pack_sectors
from tools.port.native_leaf import UnsupportedLeaf


def _image() -> bytearray:
    image = bytearray(4 * 1024 * 1024)
    # Bank-zero high mirror: pointer 0x8000 maps to base 0x8000 in this image.
    pack_into("<H", image, 0x8000, 0)
    for sector in range(SECTORS):
        pack_into("<I", image, 0x100000 + sector * 4, 0x8000)
    return image


def _write_list(image: bytearray, pointer: int, records: list[tuple[int, int, int, int]]) -> None:
    base = pointer & 0x3FFFFF
    pack_into("<H", image, base, len(records))
    offset = base + 2
    for y, x, kind, arg in records:
        pack_into("<BBBH", image, offset, y, x, kind, arg)
        offset += 5


class FieldMapTests(unittest.TestCase):
    def test_decode_and_pack_full_map(self):
        image = _image()
        sector0 = [(0, 0, 0, 0x1111), (1, 2, 3, 0x2222), (1, 2, 5, 0x3333)]  # duplicate cell
        shared = [(31, 31, 7, 0xFFFF)]
        sector1279 = [(5, 10, 1, 0x0000)]

        _write_list(image, 0xC10000, sector0)
        _write_list(image, 0xC20000, shared)
        _write_list(image, 0xC30000, sector1279)
        pack_into("<I", image, 0x100000 + 0 * 4, 0xC10000)
        pack_into("<I", image, 0x100000 + 31 * 4, 0xC20000)
        pack_into("<I", image, 0x100000 + 32 * 4, 0xC20000)  # shared list
        pack_into("<I", image, 0x100000 + 1279 * 4, 0xC30000)

        decoded = map_sectors(bytes(image))
        self.assertEqual(len(decoded), SECTORS)
        expected = [[] for _ in range(SECTORS)]
        expected[0] = [(0, 0, 0, 0x1111), (2, 1, 3, 0x2222), (2, 1, 5, 0x3333)]
        expected[31] = [(31, 31, 7, 0xFFFF)]
        expected[32] = [(31, 31, 7, 0xFFFF)]
        expected[1279] = [(10, 5, 1, 0x0000)]
        self.assertEqual(decoded, expected)

        packed = pack_sectors(decoded)
        offsets = [SECTORS + 1] * (SECTORS + 1)
        offsets[1] = SECTORS + 1 + 6
        for i in range(2, 32):
            offsets[i] = offsets[1]
        offsets[32] = offsets[31] + 2
        offsets[33] = offsets[32] + 2
        for i in range(34, 1280):
            offsets[i] = offsets[33]
        offsets[1280] = offsets[1279] + 2
        data = [
            0 | (0 << 5) | (0 << 10), 0x1111,
            2 | (1 << 5) | (3 << 10), 0x2222,
            2 | (1 << 5) | (5 << 10), 0x3333,
            31 | (31 << 5) | (7 << 10), 0xFFFF,
            31 | (31 << 5) | (7 << 10), 0xFFFF,
            10 | (5 << 5) | (1 << 10), 0x0000,
        ]
        self.assertEqual(packed, offsets + data)
        # Keys, kinds and arguments independently from the packed words.
        self.assertEqual(packed[SECTORS + 1 + 0] & 1023, 0 | (0 << 5))
        self.assertEqual(packed[SECTORS + 1 + 0] >> 10, 0)
        self.assertEqual(packed[SECTORS + 1 + 1], 0x1111)
        self.assertEqual(packed[SECTORS + 1 + 2] & 1023, 2 | (1 << 5))
        self.assertEqual(packed[SECTORS + 1 + 2] >> 10, 3)
        self.assertEqual(packed[SECTORS + 1 + 3], 0x2222)
        self.assertEqual(packed[SECTORS + 1 + 4] & 1023, 2 | (1 << 5))
        self.assertEqual(packed[SECTORS + 1 + 4] >> 10, 5)
        self.assertEqual(packed[SECTORS + 1 + 5], 0x3333)
        self.assertEqual(packed[SECTORS + 1 + 6] & 1023, 31 | (31 << 5))
        self.assertEqual(packed[SECTORS + 1 + 6] >> 10, 7)
        self.assertEqual(packed[SECTORS + 1 + 7], 0xFFFF)
        self.assertEqual(packed[SECTORS + 1 + 10] & 1023, 10 | (5 << 5))
        self.assertEqual(packed[SECTORS + 1 + 10] >> 10, 1)
        self.assertEqual(packed[SECTORS + 1 + 11], 0x0000)

    def test_exact_last_legal_bank_end_boundary(self):
        image = _image()
        # count=0 at local 0xFFFE: 0xFFFE + 2 + 0 == 65536 exactly.
        pointer = 0xC0FFFE
        pack_into("<H", image, pointer & 0x3FFFFF, 0)
        pack_into("<I", image, 0x100000, pointer)
        decoded = map_sectors(bytes(image))
        self.assertEqual(decoded[0], [])
        self.assertEqual(len(decoded), SECTORS)

    def test_reject_truncated_image(self):
        with self.assertRaisesRegex(UnsupportedLeaf, "expected a complete 4 MiB HiROM"):
            map_sectors(bytes(0x3FFFFF))

    def test_reject_invalid_bank_mapping(self):
        image = _image()
        pack_into("<I", image, 0x100000, 0x00123456)
        with self.assertRaisesRegex(UnsupportedLeaf, "sector 0: unmapped pointer \\$00123456"):
            map_sectors(bytes(image))

    def test_reject_split_count(self):
        image = _image()
        # local offset 0xFFFF means the count word straddles the bank boundary.
        pointer = 0xC0FFFF
        pack_into("<I", image, 0x100000, pointer)
        with self.assertRaisesRegex(UnsupportedLeaf, "sector 0: split count"):
            map_sectors(bytes(image))

    def test_reject_bank_crossing_record_list(self):
        image = _image()
        # count=1 at local 0xFFFE: 0xFFFE + 2 + 5 == 65541 > 65536.
        pointer = 0xC0FFFE
        base = pointer & 0x3FFFFF
        pack_into("<H", image, base, 1)
        pack_into("<BBBH", image, base + 2, 0, 0, 0, 0)
        pack_into("<I", image, 0x100000, pointer)
        with self.assertRaisesRegex(UnsupportedLeaf, "sector 0: records cross bank"):
            map_sectors(bytes(image))

    def test_reject_local_x_32(self):
        image = _image()
        _write_list(image, 0xC10000, [(0, 32, 0, 0)])
        pack_into("<I", image, 0x100000, 0xC10000)
        with self.assertRaisesRegex(UnsupportedLeaf, "sector 0, record 0: invalid local object"):
            map_sectors(bytes(image))

    def test_reject_local_y_32(self):
        image = _image()
        _write_list(image, 0xC10000, [(32, 0, 0, 0)])
        pack_into("<I", image, 0x100000, 0xC10000)
        with self.assertRaisesRegex(UnsupportedLeaf, "sector 0, record 0: invalid local object"):
            map_sectors(bytes(image))

    def test_reject_kind_8(self):
        image = _image()
        _write_list(image, 0xC10000, [(0, 0, 8, 0)])
        pack_into("<I", image, 0x100000, 0xC10000)
        with self.assertRaisesRegex(UnsupportedLeaf, "sector 0, record 0: invalid local object"):
            map_sectors(bytes(image))

    def test_reject_wrong_sector_count(self):
        with self.assertRaisesRegex(UnsupportedLeaf, "invalid map extent or index overflow"):
            pack_sectors([])

    def test_reject_packed_index_overflow(self):
        # 1280 sectors, all empty except one huge sector would be needed, but
        # easier: 1280 sectors total where packed data exceeds 65535.
        # SECTORS+1 offsets + data halfwords must fit in uint16 index space.
        # Use 1280 sectors with one record each: offsets 1281 entries + 2560 data = 3841, ok.
        # Need offsets[-1] > 65535. Make many records in sectors.
        # 64256/2 = 32128 records would give 1281 + 64256 = 65537.
        sectors = [[] for _ in range(SECTORS)]
        # Spread records across sectors to keep it simple; total record count controls overflow.
        records_needed = (65536 - (SECTORS + 1)) // 2 + 1  # first count that overflows
        # 65536-1281 = 64255, //2 = 32127, +1 = 32128 records => data 64256, total 65537
        for i in range(records_needed):
            sectors[i % SECTORS].append((0, 0, 0, i & 0xFFFF))
        with self.assertRaisesRegex(UnsupportedLeaf, "invalid map extent or index overflow"):
            pack_sectors(sectors)

    def test_pack_accepts_exact_16bit_limit(self):
        # Exact limit: offsets[-1] == 65535 should be accepted.
        sectors = [[] for _ in range(SECTORS)]
        records_needed = (65535 - (SECTORS + 1)) // 2  # 64254//2 = 32127
        for i in range(records_needed):
            sectors[i % SECTORS].append((0, 0, 0, i & 0xFFFF))
        packed = pack_sectors(sectors)
        self.assertEqual(len(packed), 65535)
        self.assertEqual(packed[SECTORS], 65535)


if __name__ == "__main__":
    unittest.main()
