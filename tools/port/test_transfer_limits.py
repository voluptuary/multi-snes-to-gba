"""Synthetic host checks for signed DEY loop limits in native transfers.

Relocated copy and fill byte loops live in a tiny synthetic HiROM image, not
in game bytes. Their generated C is compiled with strict host cc flags and
exercised through ctypes; no cartridge, emulator or shared output is used.
"""
from ctypes import CDLL, POINTER, addressof, c_uint8, c_uint16, c_uint32, cast
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.native_transfer import lower_transfer


COPY_PC = 0xC00800
FILL_PC = 0xC00900
# Same loop shapes as the save transfers, with synthetic relocated pointers.
COPY_TEMPLATE = bytes.fromhex("a8 e2 20 80 04 b7 12 97 0e 88 10 f9 c2 30 6b")
FILL_TEMPLATE = bytes.fromhex("e2 20 9b 88 30 04 97 0e 80 f9 c2 30 6b")
COPY_SOURCE_DP = 0x44
COPY_DESTINATION_DP = 0x3A
FILL_DESTINATION_DP = 0x2E

COUNTS = (0x0000, 0x0001, 0x7FFF, 0x8000, 0x8001, 0xFFFF)
SIZE = 0x8000
GUARD_SIZE = 64
GUARD_BYTE = 0xA5
# Every byte differs from GUARD_BYTE, and src[0] exercises the retained low byte.
SOURCE_BYTES = bytes(
    0x5A if i == 0 else 0x30 + ((i * 7) % 0x60) for i in range(SIZE)
)
FILL_A_VALUES = (0x0000, 0x1234, 0xBEEF, 0xFFFF)
OVERLAP_DELTAS = (1, 0x40)


def relocated_image() -> bytes:
    image = bytearray(65536)
    copy = bytearray(COPY_TEMPLATE)
    copy[6] = COPY_SOURCE_DP
    copy[8] = COPY_DESTINATION_DP
    fill = bytearray(FILL_TEMPLATE)
    fill[7] = FILL_DESTINATION_DP
    image[COPY_PC-0xC00000:COPY_PC-0xC00000+len(copy)] = copy
    image[FILL_PC-0xC00000:FILL_PC-0xC00000+len(fill)] = fill
    return bytes(image)


def reference_copy(dst, dst_offset, src, src_offset, count):
    """Descending copy loop with bit 15 tested before each body."""
    y = count & 0xFFFF
    a = count & 0xFFFF
    while True:
        y = (y - 1) & 0xFFFF
        if y & 0x8000:
            break
        a = (a & 0xFF00) | src[src_offset + y]
        dst[dst_offset + y] = a & 0xFF
    return (y << 16) | a


def reference_fill(dst, dst_offset, a, count):
    """Descending fill loop with bit 15 tested before each body."""
    y = count & 0xFFFF
    value = a & 0xFF
    while True:
        y = (y - 1) & 0xFFFF
        if y & 0x8000:
            break
        dst[dst_offset + y] = value
    return (y << 16) | (a & 0xFFFF)


def final_y(count):
    return 0xFFFF if count <= SIZE else (count - 1) & 0xFFFF


class TransferLimitTests(TestCase):
    def compile_transfers(self):
        image = relocated_image()
        copy = lower_transfer(image, COPY_PC, False)
        fill = lower_transfer(image, FILL_PC, True)
        self.assertEqual(
            (copy.start, copy.end, copy.copy, copy.m8,
             copy.source, copy.destination),
            (COPY_PC, COPY_PC+len(COPY_TEMPLATE), True, False,
             COPY_SOURCE_DP, COPY_DESTINATION_DP),
        )
        self.assertEqual(
            (fill.start, fill.end, fill.copy, fill.m8,
             fill.source, fill.destination),
            (FILL_PC, FILL_PC+len(FILL_TEMPLATE), False, True,
             None, FILL_DESTINATION_DP),
        )
        folder = Path(self.enterContext(TemporaryDirectory()))
        binary = folder / "transfers.so"
        source = "#include <stdint.h>\n" + copy.emit() + fill.emit()
        run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
             "-fPIC", "-shared", "-x", "c", "-", "-o", binary],
            input=source, text=True, check=True)
        library = CDLL(str(binary))
        copy_fn = getattr(library, copy.name)
        copy_fn.argtypes = (POINTER(c_uint8), POINTER(c_uint8), c_uint16)
        copy_fn.restype = c_uint32
        fill_fn = getattr(library, fill.name)
        fill_fn.argtypes = (POINTER(c_uint8), c_uint16, c_uint16)
        fill_fn.restype = c_uint32
        return library, copy_fn, fill_fn

    def c_array(self, data):
        return (c_uint8 * len(data)).from_buffer_copy(data)

    def c_pointer(self, array, offset):
        return cast(addressof(array)+offset, POINTER(c_uint8))

    def test_copy_count_boundaries_and_packed_result(self):
        library, copy_fn, _ = self.compile_transfers()
        self.assertIsNotNone(library)
        initial_dst = bytes([GUARD_BYTE]) * (GUARD_SIZE + SIZE + GUARD_SIZE)
        for count in COUNTS:
            with self.subTest(count=count):
                dst = self.c_array(initial_dst)
                src = self.c_array(SOURCE_BYTES)
                result = copy_fn(
                    self.c_pointer(dst, GUARD_SIZE),
                    self.c_pointer(src, 0),
                    count,
                )
                expected_dst = bytearray(initial_dst)
                expected_result = reference_copy(
                    expected_dst, GUARD_SIZE, SOURCE_BYTES, 0, count)
                if 0 < count <= SIZE:
                    expected_a = (count & 0xFF00) | SOURCE_BYTES[0]
                else:
                    expected_a = count
                self.assertEqual(
                    expected_result, (final_y(count) << 16) | expected_a)
                self.assertEqual(result, expected_result)
                actual = bytes(dst)
                self.assertEqual(actual, bytes(expected_dst))
                self.assertEqual(bytes(src), SOURCE_BYTES)
                self.assertEqual(
                    actual[:GUARD_SIZE], bytes([GUARD_BYTE]) * GUARD_SIZE)
                self.assertEqual(
                    actual[GUARD_SIZE+SIZE:],
                    bytes([GUARD_BYTE]) * GUARD_SIZE)
                region = actual[GUARD_SIZE:GUARD_SIZE+SIZE]
                self.assertEqual(
                    sum(byte != GUARD_BYTE for byte in region),
                    count if count <= SIZE else 0,
                )

    def test_fill_count_boundaries_and_packed_result(self):
        library, _, fill_fn = self.compile_transfers()
        self.assertIsNotNone(library)
        initial_dst = bytes([GUARD_BYTE]) * (GUARD_SIZE + SIZE + GUARD_SIZE)
        for count in COUNTS:
            for a_in in FILL_A_VALUES:
                with self.subTest(count=count, a=a_in):
                    dst = self.c_array(initial_dst)
                    result = fill_fn(self.c_pointer(dst, GUARD_SIZE),
                                     a_in, count)
                    expected_dst = bytearray(initial_dst)
                    expected_result = reference_fill(
                        expected_dst, GUARD_SIZE, a_in, count)
                    self.assertEqual(
                        expected_result, (final_y(count) << 16) | a_in)
                    self.assertEqual(result, expected_result)
                    actual = bytes(dst)
                    self.assertEqual(actual, bytes(expected_dst))
                    self.assertEqual(
                        actual[:GUARD_SIZE], bytes([GUARD_BYTE]) * GUARD_SIZE)
                    self.assertEqual(
                        actual[GUARD_SIZE+SIZE:],
                        bytes([GUARD_BYTE]) * GUARD_SIZE)
                    region = actual[GUARD_SIZE:GUARD_SIZE+SIZE]
                    self.assertEqual(
                        sum(byte != GUARD_BYTE for byte in region),
                        count if count <= SIZE else 0,
                    )

    def test_overlapping_copy_both_directions_uses_descending_reference(self):
        library, copy_fn, _ = self.compile_transfers()
        self.assertIsNotNone(library)
        for delta in OVERLAP_DELTAS:
            length = GUARD_SIZE + SIZE + delta + GUARD_SIZE
            background = bytes(
                (i * 29 + 0x11) & 0xFF for i in range(length))
            for direction in ("dst_before_src", "src_before_dst"):
                if direction == "dst_before_src":
                    dst_offset, src_offset = GUARD_SIZE, GUARD_SIZE + delta
                else:
                    src_offset, dst_offset = GUARD_SIZE, GUARD_SIZE + delta
                initial = bytearray(background)
                initial[src_offset:src_offset+SIZE] = SOURCE_BYTES
                for count in COUNTS:
                    with self.subTest(delta=delta, direction=direction,
                                      count=count):
                        memory = self.c_array(bytes(initial))
                        result = copy_fn(
                            self.c_pointer(memory, dst_offset),
                            self.c_pointer(memory, src_offset),
                            count,
                        )
                        expected = bytearray(initial)
                        expected_result = reference_copy(
                            expected, dst_offset, expected, src_offset, count)
                        self.assertEqual(result, expected_result)
                        actual = bytes(memory)
                        self.assertEqual(actual, bytes(expected))
                        self.assertEqual(
                            actual[:GUARD_SIZE], bytes(initial[:GUARD_SIZE]))
                        union_end = GUARD_SIZE + delta + SIZE
                        self.assertEqual(
                            actual[union_end:], bytes(initial[union_end:]))
                        if direction == "dst_before_src":
                            # Source tail beyond the destination span is untouched.
                            tail_start = GUARD_SIZE + SIZE
                            tail_end = tail_start + delta
                            self.assertEqual(
                                actual[tail_start:tail_end],
                                bytes(initial[tail_start:tail_end]))
                        else:
                            # Source prefix below the destination span is untouched.
                            self.assertEqual(
                                actual[GUARD_SIZE:GUARD_SIZE+delta],
                                bytes(initial[GUARD_SIZE:GUARD_SIZE+delta]))
