"""Synthetic BPS encoder and independent reader interoperability tests."""
from pathlib import Path
from subprocess import run
from sys import executable
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.bps import apply
from tools.port.collection_delta import encode, number


class DeltaTests(TestCase):
    def test_isolated_patch_application_requires_only_source_and_patch(self):
        reader = Path(__file__).with_name("bps.py").resolve()
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            original = folder / "input.sfc"
            patch = folder / "change.bps"
            output = folder / "result.gba"
            source = bytes(range(128))
            target = source[16:48] + b"xyz"*100
            patch.write_bytes(encode(source, target)[0])
            command = [executable, "-I", reader, original.name, patch.name, output.name]
            for invalid in (bytes(512)+source, source[::-1]):
                original.write_bytes(invalid)
                result = run(command, cwd=tmp, capture_output=True)
                self.assertIn(b"checksum mismatch", result.stderr)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(output.exists())
            original.write_bytes(source)
            run(command, cwd=tmp, check=True)
            self.assertEqual(output.read_bytes(), target)
            output.write_bytes(b"existing")
            self.assertNotEqual(run(command, cwd=tmp, capture_output=True).returncode, 0)
            self.assertEqual(output.read_bytes(), b"existing")

    def test_biased_integer_boundaries(self):
        for value, expected in ((0, "80"), (127, "ff"), (128, "0080"), (255, "7f80"),
                                (16511, "7fff"), (16512, "000080")):
            self.assertEqual(number(value), bytes.fromhex(expected))
        with self.assertRaises(ValueError):
            number(-1)

    def test_four_commands_and_backward_copies(self):
        source = bytes(range(128))
        target = (source[:16]+b"new"+source[80:104]+source[24:40]+b"abc"*1000
                  +b"new"+source[80:104]+b"abc"*5+b"!")
        patch, counts = encode(source, target)
        self.assertTrue(all(counts.values()))
        self.assertEqual(sum(counts.values()), len(target))
        self.assertEqual(apply(source, patch), target)
        self.assertEqual(encode(source, target), (patch, counts))
        self.assertLess(len(patch), len(target))

    def test_size_changes_and_overlap(self):
        for source, target in ((b"", b""), (b"", b"abcdefg"), (b"a"*8, b""),
                               (b"a"*8, b"a"*8), (b"abcd", b"z"*65536),
                               (bytes(range(256))*8, b"short")):
            patch, counts = encode(source, target)
            self.assertEqual(apply(source, patch), target)
            self.assertEqual(sum(counts.values()), len(target))

    def test_reject_modified_source_or_delta(self):
        source = bytes(range(128))
        patch, _ = encode(source, source[32:]+b"tail")
        for wrong in (b"\0"*512+source, source[:-1]+b"\0"):
            with self.assertRaises(ValueError):
                apply(wrong, patch)
        damaged = bytearray(patch)
        damaged[9] ^= 1
        with self.assertRaises(ValueError):
            apply(source, damaged)
