"""Synthetic BPS reader malformed-stream coverage."""
from unittest import TestCase
from zlib import crc32

from tools.port.bps import apply
from tools.port.collection_delta import number


def int_bytes(n):
    return number(n)


def cmd_bytes(mode, count):
    return int_bytes(((count - 1) << 2) | mode)


def delta_bytes(delta):
    return int_bytes(delta)


def signed_delta(cursor, offset):
    delta = offset - cursor
    return 2 * abs(delta) + (1 if delta < 0 else 0)


def lit_bytes(data):
    return cmd_bytes(1, len(data)) + data


def src_copy_bytes(count):
    return cmd_bytes(0, count)


def src_copy_at_bytes(offset, count, cursor):
    return cmd_bytes(2, count) + delta_bytes(signed_delta(cursor, offset))


def tgt_copy_at_bytes(offset, count, cursor):
    return cmd_bytes(3, count) + delta_bytes(signed_delta(cursor, offset))


def fix_patch(patch):
    """Recompute the trailing patch checksum after mutating patch[:-4]."""
    patch = bytearray(patch)
    patch[-4:] = crc32(bytes(patch[:-4])).to_bytes(4, "little")
    return bytes(patch)


def build_patch(source, target_size, metadata=b"", commands=b"",
                target=None, target_crc=None, metadata_len=None):
    patch = bytearray(b"BPS1")
    patch += int_bytes(len(source))
    patch += int_bytes(target_size)
    patch += int_bytes(len(metadata) if metadata_len is None else metadata_len)
    patch += metadata
    patch += commands
    if target is not None:
        if target_crc is None:
            target_crc = crc32(target).to_bytes(4, "little")
    elif target_crc is None:
        target_crc = b"\x00\x00\x00\x00"
    patch += crc32(source).to_bytes(4, "little")
    patch += target_crc
    patch += crc32(bytes(patch)).to_bytes(4, "little")
    return bytes(patch)


SOURCE = b"0123456789abcdef"


class BpsErrorTests(TestCase):
    def assertBpsError(self, source, patch, message):
        with self.assertRaises(ValueError) as ctx:
            apply(source, patch)
        self.assertEqual(str(ctx.exception), message)


class ValidTests(BpsErrorTests):
    def test_mode_0_literal_and_offset_copies(self):
        commands = (lit_bytes(b"AB")
                    + tgt_copy_at_bytes(0, 2, 0)
                    + tgt_copy_at_bytes(0, 2, 2)
                    + src_copy_at_bytes(4, 4, 0)
                    + src_copy_bytes(2)
                    + lit_bytes(b"Q"))
        target = b"ABABAB4567abQ"
        patch = build_patch(SOURCE, len(target), commands=commands, target=target)
        self.assertEqual(apply(SOURCE, patch), target)

    def test_overlapping_target_copy_with_metadata(self):
        commands = lit_bytes(b"A") + tgt_copy_at_bytes(0, 8, 0)
        target = b"A" * 9
        metadata = b"\x01\x02"
        patch = build_patch(SOURCE, len(target), metadata=metadata,
                            commands=commands, target=target)
        self.assertEqual(apply(SOURCE, patch), target)


class MalformedTests(BpsErrorTests):
    def test_truncated_metadata(self):
        patch = build_patch(SOURCE, 4, metadata=b"", commands=b"", metadata_len=4)
        self.assertBpsError(SOURCE, patch, "Truncated BPS metadata")

    def test_truncated_metadata_short(self):
        patch = build_patch(SOURCE, 4, metadata=b"\x01", metadata_len=2)
        self.assertBpsError(SOURCE, patch, "Truncated BPS metadata")

    def test_truncated_literal(self):
        commands = cmd_bytes(1, 5) + b"\x41\x42"
        patch = build_patch(SOURCE, 16, commands=commands)
        self.assertBpsError(SOURCE, patch, "Truncated BPS literal")

    def test_unterminated_integer(self):
        patch = build_patch(SOURCE, 4, commands=b"\x01")
        self.assertBpsError(SOURCE, patch, "Invalid BPS integer")

    def test_target_overflow(self):
        commands = src_copy_bytes(5)
        patch = build_patch(SOURCE, 4, commands=commands)
        self.assertBpsError(SOURCE, patch, "Output overflow")

    def test_source_copy_overrun(self):
        commands = src_copy_at_bytes(14, 4, 0)
        patch = build_patch(SOURCE, 16, commands=commands)
        self.assertBpsError(SOURCE, patch, "Invalid copy offset")

    def test_target_copy_before_any_output(self):
        commands = tgt_copy_at_bytes(0, 1, 0)
        patch = build_patch(SOURCE, 4, commands=commands)
        self.assertBpsError(SOURCE, patch, "Invalid copy offset")

    def test_negative_copy_offset(self):
        commands = src_copy_at_bytes(0, 1, 0) + src_copy_at_bytes(-1, 1, 1)
        patch = build_patch(SOURCE, 4, commands=commands)
        self.assertBpsError(SOURCE, patch, "Invalid copy offset")

    def test_bad_final_target_crc(self):
        target = b"Q"
        patch = bytearray(build_patch(SOURCE, 1, commands=lit_bytes(b"Q"), target=target))
        patch[-8] ^= 0xFF
        patch = fix_patch(patch)
        self.assertBpsError(SOURCE, patch, "Target verification failed")
