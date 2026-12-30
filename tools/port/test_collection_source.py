"""Host unit tests for standalone build source, patch and selector cache guards.

Covers ``tools/port/collection_source.py`` (clean US EarthBound source
validation and patch/cached-output validation) and
``tools.port.launcher_art`` (selector artwork cache validation) using
synthetic fixtures and temporary module roots. No real build outputs are
written by the unit tests.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zipfile import ZipFile
from zlib import crc32

from tools.port import collection_source as collection_source
from tools.port import launcher_art

# Real repository root, used only for the optional verified local cache.
REAL_ROOT = collection_source.ROOT
LOCAL = REAL_ROOT / "build"


def structural_patch(expected, source_crc=0xDC9BB451):
    """Build a patch that passes collection_source's structural checks."""
    body = bytearray(b"BPS1" + b"\x00" * 24)
    body[-12:-8] = source_crc.to_bytes(4, "little")
    body[-8:-4] = expected.to_bytes(4, "little")
    body[-4:] = crc32(bytes(body[:-4])).to_bytes(4, "little")
    return bytes(body)


def write_zip(path, entries):
    with ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)


def patch_entries(expecteds):
    return {f"{name}.bps": structural_patch(expected) for name, expected in expecteds.items()}


class SourceGuardTestCase(unittest.TestCase):
    """Temporary module root and a scrubbed environment for prepare()."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tbc-src-"))
        root_patch = mock.patch.object(collection_source, "ROOT", self.tmp)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        env_patch = mock.patch.dict(os.environ)
        env_patch.start()
        os.environ.pop("EARTHBOUND", None)
        os.environ.pop("TEBC_PATCHES", None)
        self.addCleanup(env_patch.stop)

    def set_patches(self, entries):
        path = self.tmp / "Patches.zip"
        write_zip(path, entries)
        self.set_env(TEBC_PATCHES=str(path))
        return path

    def set_env(self, **kwargs):
        for key, value in kwargs.items():
            os.environ[key] = value


class SourceInputTests(SourceGuardTestCase):
    def expect_source_rejection(self):
        with self.assertRaises(ValueError) as ctx:
            collection_source.prepare()
        self.assertIn(
            "expected clean, unheadered EarthBound (USA)", str(ctx.exception))

    def test_wrong_length_source_rejected(self):
        source = self.tmp / "bad.sfc"
        source.write_bytes(b"not a rom")
        self.set_env(EARTHBOUND=str(source))
        self.expect_source_rejection()

    def test_wrong_crc_source_rejected(self):
        source = self.tmp / "bad.sfc"
        data = bytearray(3145728)
        data[0] ^= 0xFF
        source.write_bytes(data)
        self.set_env(EARTHBOUND=str(source))
        self.expect_source_rejection()

    def test_headered_source_rejected(self):
        source = self.tmp / "bad.sfc"
        source.write_bytes(b"SNS1" + bytes(64))
        self.set_env(EARTHBOUND=str(source))
        self.expect_source_rejection()

    def test_explicit_missing_earthbound(self):
        self.set_env(EARTHBOUND=str(self.tmp / "missing.sfc"))
        with self.assertRaises(FileNotFoundError):
            collection_source.prepare()


class PatchStructureTests(SourceGuardTestCase):
    def test_patch_wrong_magic(self):
        self.set_patches({"01 EBBR.bps": b"NOPE" + bytes(40)})
        with self.assertRaises(ValueError) as ctx:
            collection_source.prepare()
        self.assertIn("wrong US source or patch revision", str(ctx.exception))

    def test_patch_wrong_checksum(self):
        patch = bytearray(structural_patch(0x51BC901B))
        patch[-1] ^= 0xFF
        self.set_patches({"01 EBBR.bps": bytes(patch)})
        with self.assertRaises(ValueError) as ctx:
            collection_source.prepare()
        self.assertIn("wrong US source or patch revision", str(ctx.exception))

    def test_patch_wrong_source_metadata(self):
        self.set_patches({"01 EBBR.bps": structural_patch(0x51BC901B, source_crc=0)})
        with self.assertRaises(ValueError) as ctx:
            collection_source.prepare()
        self.assertIn("wrong US source or patch revision", str(ctx.exception))

    def test_patch_wrong_target_metadata(self):
        self.set_patches({"01 EBBR.bps": structural_patch(0x12345678)})
        with self.assertRaises(ValueError) as ctx:
            collection_source.prepare()
        self.assertIn("wrong US source or patch revision", str(ctx.exception))


class CachedOutputTests(SourceGuardTestCase):
    def test_wrong_cached_output(self):
        build = self.tmp / "build"
        build.mkdir()
        (build / "01 EBBR.sfc").write_bytes(b"junk")
        entries = patch_entries({
            "01 EBBR": 0x51BC901B,
            "02 EBGSB": 0xF096A9AD,
        })
        self.set_patches(entries)
        with self.assertRaises(ValueError) as ctx:
            collection_source.prepare()
        self.assertIn("wrong patched image", str(ctx.exception))


class CleanSourceTests(SourceGuardTestCase):
    def write_cached_outputs(self):
        build = self.tmp / "build"
        build.mkdir(exist_ok=True)
        (build / "01 EBBR.sfc").write_bytes(b"cached ebb r")
        (build / "02 EBGSB.sfc").write_bytes(b"cached ebg sb")

    def write_default_source(self, data):
        folder = self.tmp / "build/inputs"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "EarthBound (USA).sfc").write_bytes(data)

    def test_absent_default_requires_input_even_with_cached_outputs(self):
        self.write_cached_outputs()
        with self.assertRaises(FileNotFoundError):
            collection_source.clean_source()
        self.assertIsNone(collection_source.clean_source(required=False))

    def test_explicit_missing_path_raises_in_both_modes(self):
        self.write_cached_outputs()
        self.set_env(EARTHBOUND=str(self.tmp / "missing.sfc"))
        for required in (True, False):
            with self.subTest(required=required):
                with self.assertRaises(FileNotFoundError):
                    collection_source.clean_source(required=required)

    def test_invalid_default_source_fails_in_both_modes(self):
        self.write_cached_outputs()
        wrong_crc = bytearray(3145728)
        wrong_crc[0] = 1
        for label, data in (("wrong-length", b"not a rom"),
                            ("wrong-crc", bytes(wrong_crc))):
            with self.subTest(case=label):
                self.write_default_source(data)
                for required in (True, False):
                    with self.subTest(required=required):
                        with self.assertRaises(ValueError) as ctx:
                            collection_source.clean_source(required=required)
                        self.assertIn(
                            "expected clean, unheadered EarthBound (USA)",
                            str(ctx.exception))


class SecondPatchFailureTests(SourceGuardTestCase):
    @unittest.skipUnless(
        (LOCAL / "01 EBBR.sfc").is_file() and (LOCAL / "Patches070326.zip").is_file(),
        "verified local cache unavailable")
    def test_earlier_output_unchanged_when_second_patch_fails(self):
        build = self.tmp / "build"
        build.mkdir()
        first = (LOCAL / "01 EBBR.sfc").read_bytes()
        (build / "01 EBBR.sfc").write_bytes(first)
        entries = {}
        with ZipFile(LOCAL / "Patches070326.zip") as archive:
            entries["01 EBBR.bps"] = archive.read("01 EBBR.bps")
        entries["02 EBGSB.bps"] = b"not a patch"
        path = self.tmp / "Patches.zip"
        write_zip(path, entries)
        self.set_env(TEBC_PATCHES=str(path))
        with self.assertRaises(ValueError) as ctx:
            collection_source.prepare()
        self.assertIn("wrong US source or patch revision", str(ctx.exception))
        self.assertEqual((build / "01 EBBR.sfc").read_bytes(), first)


SELECTOR_SLICES = ((4, 156), (0x6E5794, 82 * 32), (0x708194, 2048),
                    (0x705994, 32), (0x6DD794, 641 * 32), (0x706194, 2048),
                    (0x705794, 32))
SELECTOR_TOTAL = sum(size for _, size in SELECTOR_SLICES)
SELECTOR_CRC = 0x80198FF0
SELECTOR_CACHE = "selector-art.bin"
SELECTOR_DONOR = "Mother 1+2 (Japan).gba"


class SelectorAssetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tbc-sel-"))
        out_patch = mock.patch.object(launcher_art, "OUT", self.tmp)
        out_patch.start()
        self.addCleanup(out_patch.stop)
        build_patch = mock.patch.object(launcher_art, "BUILD", self.tmp / "build")
        build_patch.start()
        self.addCleanup(build_patch.stop)

    def test_cache_truncated_rejected_without_donor(self):
        cache = self.tmp / SELECTOR_CACHE
        cache.write_bytes(bytes(100))
        with self.assertRaises(ValueError) as ctx:
            list(launcher_art.selector_assets())
        self.assertIn("bad selector artwork cache", str(ctx.exception))

    def test_cache_same_size_corruption_rejected_without_donor(self):
        cache = self.tmp / SELECTOR_CACHE
        cache.write_bytes(bytes(SELECTOR_TOTAL))
        with self.assertRaises(ValueError) as ctx:
            list(launcher_art.selector_assets())
        self.assertIn("bad selector artwork cache", str(ctx.exception))

    def test_missing_cache_and_no_donor(self):
        with self.assertRaises(FileNotFoundError):
            list(launcher_art.selector_assets())

    def test_cache_built_from_donor(self):
        donor = REAL_ROOT / "build/inputs" / SELECTOR_DONOR
        if not donor.is_file():
            self.skipTest("selector donor artwork unavailable")
        inputs = self.tmp / "build" / "inputs"
        inputs.mkdir(parents=True)
        (inputs / SELECTOR_DONOR).write_bytes(donor.read_bytes())
        slices = list(launcher_art.selector_assets())
        self.assertEqual([len(s) for s in slices], [size for _, size in SELECTOR_SLICES])
        cache = self.tmp / SELECTOR_CACHE
        self.assertTrue(cache.is_file())
        data = cache.read_bytes()
        self.assertEqual(len(data), SELECTOR_TOTAL)
        self.assertEqual(crc32(data), SELECTOR_CRC)

    def test_verified_local_cache_slices(self):
        source = REAL_ROOT / "build/native" / SELECTOR_CACHE
        if not source.is_file():
            self.skipTest("verified local selector cache unavailable")
        cache = self.tmp / SELECTOR_CACHE
        cache.write_bytes(source.read_bytes())
        slices = list(launcher_art.selector_assets())
        self.assertEqual([len(s) for s in slices], [size for _, size in SELECTOR_SLICES])
        data = b"".join(slices)
        self.assertEqual(len(data), SELECTOR_TOTAL)
        self.assertEqual(crc32(data), SELECTOR_CRC)


if __name__ == "__main__":
    unittest.main()
