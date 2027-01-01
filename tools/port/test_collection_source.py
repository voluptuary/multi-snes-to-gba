"""Host unit tests for standalone build source, patch and selector cache guards.

Covers ``tools/port/collection_source.py`` (clean US EarthBound source
validation and patch/cached-output validation) and
``tools.port.launcher_art`` (selector artwork cache validation) using
synthetic fixtures and temporary module roots. No real build outputs are
written by the unit tests.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zipfile import ZipFile
from zlib import crc32

from PIL import Image

from tools.port import collection_source as collection_source
from tools.port import automation, launcher_art, menu_probe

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
    def test_loose_inputs_private_allowlist_and_no_mixing_with_zip(self):
        folder = self.tmp / "build/inputs"
        folder.mkdir(parents=True)
        (folder / "unrelated.txt").touch()
        (folder / "02 EBGSB.bps").touch()
        (folder / "start.png").touch()
        write_zip(self.tmp / "build/Patches070326.zip", {"01 EBBR.bps": b"bad"})
        with self.assertRaisesRegex(FileNotFoundError, "01 EBBR.bps"):
            collection_source.prepare()
        with mock.patch.object(automation, "ROOT", self.tmp), \
                mock.patch.object(launcher_art, "BUILD", self.tmp / "build"):
            selected = {str(dest) for src, dest in automation.private_inputs()}
        self.assertEqual(selected, {"tools/bin/asar", "tools/bin/snes9x_libretro.so",
            "build/inputs/01 EBBR.bps", "build/inputs/02 EBGSB.bps",
            "build/inputs/EarthBound (USA).sfc", "build/inputs/Mother 1+2 (Japan).gba",
            "build/inputs/start.png"})
        (folder / "01 EBBR.bps").write_bytes(structural_patch(0xF096A9AD))
        with self.assertRaisesRegex(ValueError, "01 EBBR: wrong US source or patch revision"):
            collection_source.prepare()

    def test_custom_mode3_image_precedes_legacy_jpeg(self):
        with mock.patch.object(launcher_art, "BUILD", self.tmp):
            (self.tmp / "inputs").mkdir()
            (self.tmp / "tebc-start.jpg").write_bytes(b"not an image")
            path = self.tmp / "inputs/start.png"
            Image.new("RGB", (256,224)).save(path)
            with self.assertRaisesRegex(ValueError, "240x160"):
                launcher_art.start_image()
            im = Image.new("RGB", (240,160), (255, 7, 0))
            im.putpixel((239,159), (0,8,248))
            im.save(path)
            self.assertEqual(launcher_art.bitmap(launcher_art.start_image()),
                             [31]*38399 + [31*1024+32])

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


class OpeningCacheTests(unittest.TestCase):
    """Use independent synthetic patches and no emulator or local ROM input."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "scene-assets.json"
        self.games = {"ebbr": b"first", "ebgsb": b"second"}
        self.core = self.root / "core"
        self.core.write_bytes(b"host")
        self.enterContext(mock.patch.dict(os.environ, SNES9X_CORE=str(self.core)))
        self.enterContext(mock.patch.object(menu_probe, "BUILD", self.root))
        self.enterContext(mock.patch("tools.port.reset_contracts.verified_images",
                                     side_effect=self.games.items))
        self.full = self.enterContext(mock.patch("tools.port.menu_art.menu_header",
                                                 side_effect=self.generate))
        self.partial = self.enterContext(mock.patch("tools.port.menu_art.recapture_opening",
                                                    side_effect=self.opening))
        menu_probe.scene_assets()

    def generate(self, path):
        path.write_bytes(b"shared menu")
        for game in self.games:
            folder = path.parent / game
            folder.mkdir()
            (folder / (menu_probe.SCENE_TITLE_PREFIXES[game]+"0.png")).write_bytes(b"title")
            self.opening(game, self.games[game], path.parent)
            (folder / "obsolete.png").write_bytes(b"prior samples")

    def opening(self, game, image, root):
        self.assertEqual(image, self.games[game])
        folder = root / game
        folder.mkdir(exist_ok=True)
        header, timing = (("eb_intro_art.h", "intro-timing.txt") if game == "ebbr"
                          else ("eb_onett.h", "onett-palette-ref.bin"))
        (root / header).write_bytes(image)
        (folder / timing).write_bytes(image)
        for key in menu_probe.SCENE_REQUIRED:
            if key.startswith(game+"/") and key.endswith("-events.bin"):
                (root / key).write_bytes(image)
        (folder / "room.png").write_bytes(image)

    def invalidate(self, *modules):
        old = json.loads(self.manifest.read_text())
        for key in modules:
            old["inputs"][key] = "old"
        self.manifest.write_text(json.dumps(old))

    def test_rebuilds_only_affected_opening(self):
        for game, modules in menu_probe.OPENING_MODULES.items():
            with self.subTest(game=game):
                self.invalidate(*modules)
                before = json.loads(self.manifest.read_text())["outputs"]
                menu_probe.scene_assets()
                after = json.loads(self.manifest.read_text())["outputs"]
                self.assertEqual(set(before)-set(after), {game+"/obsolete.png"})
                self.assertEqual(after, {k: before[k] for k in after})
                self.partial.assert_called_once_with(game, self.games[game], mock.ANY)
                self.partial.reset_mock()
                menu_probe.scene_assets()
                self.partial.assert_not_called()
                self.full.assert_called_once()

    def test_shared_changes_and_corruption_force_full_capture(self):
        for change in (("port/menu_art",), ("port/lamp_battle", "port/onett_art"), ("ebgsb",)):
            self.invalidate(*change)
            menu_probe.scene_assets()
        self.invalidate("port/lamp_battle")
        (self.root / menu_probe.FRAME_CACHE).unlink()
        menu_probe.scene_assets()
        self.assertEqual(self.full.call_count, 5)
        self.partial.assert_not_called()

    def test_rejects_incomplete_or_foreign_opening_before_publication(self):
        self.invalidate("port/onett_art")
        before = self.manifest.read_bytes()
        for file in ("eb_onett.h", "eb_intro_art.h"):
            self.partial.side_effect = lambda game, image, root: (root / file).write_bytes(b"x")
            with self.assertRaises(ValueError):
                menu_probe.scene_assets()
            self.assertEqual(self.manifest.read_bytes(), before)
            self.assertEqual((self.root / "eb_onett.h").read_bytes(), b"second")
            self.assertEqual((self.root / "eb_intro_art.h").read_bytes(), b"first")


if __name__ == "__main__":
    unittest.main()
