"""ROM-free regression checks for route playback and scene diagnostics."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, call, patch
from zipfile import ZipFile

from PIL import Image

from tools.port import hardware_test, menu_probe
from tools.port.beginnings_art import swirl_objects, swirl_windows
from tools.port.fidelity import FRAME_CACHE, Fidelity, Route
from tools.port.scene_checks import Playback


class PlaybackTests(unittest.TestCase):
    """Mocked playback bus contract: keys once, then exactly N frames."""

    def test_advance_sends_keys_once_before_frames(self):
        gba = MagicMock()
        playback = Playback(gba, MagicMock())
        playback.advance(1, 3)
        self.assertEqual(gba.mock_calls, [
            call.gba_keys(1), call.gba_frame(), call.gba_frame(), call.gba_frame()])
        playback.advance(0, 10)
        self.assertEqual(gba.gba_keys.call_args_list, [call(1), call(0)])
        self.assertEqual(gba.mock_calls[4:], [call.gba_keys(0)] + [call.gba_frame()] * 10)
        self.assertEqual(gba.gba_frame.call_count, 13)

    def test_advance_rejects_nonpositive_frames_before_bus_calls(self):
        gba = MagicMock()
        playback = Playback(gba, MagicMock())
        for frames in (0, -1, -5):
            with self.assertRaises(ValueError):
                playback.advance(1, frames)
            gba.gba_keys.assert_not_called()
            gba.gba_frame.assert_not_called()

    def test_beginnings_roll_times_out_after_twelve_frames(self):
        gba = MagicMock()
        gba.gba_read.return_value = 0
        checks = MagicMock()
        playback = Playback(gba, checks)
        with self.assertRaisesRegex(ValueError, "Beginnings intro did not start"):
            playback.beginnings_roll()
        self.assertEqual(gba.gba_frame.call_count, 12)
        keys = [c.args[0] for c in gba.gba_keys.call_args_list]
        self.assertEqual(keys, [1, 1, 1] + [0] * 9)
        checks.reference.assert_not_called()


class SceneTests(unittest.TestCase):
    def setUp(self):
        # Don't mix intentionally failing synthetic reports with live results.
        output = redirect_stdout(StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.rom = self.folder / "fixture.gba"
        self.rom.write_bytes(b"test")
        self.black = Image.new("RGB", (240, 160))
        self.sources = [("ebbr", b"first"), ("ebgsb", b"second")]
        self.assets = dict(inputs={g: sha256(b).hexdigest() for g, b in self.sources}, outputs={})
        pixels = BytesIO()
        self.black.save(pixels, format="PNG")
        self.digest = sha256(pixels.getvalue()).hexdigest()
        self.archive = self.folder / FRAME_CACHE
        with ZipFile(self.archive, "w") as cache:
            cache.writestr(self.digest, pixels.getvalue())
        for game, _ in self.sources:
            folder = self.folder / game
            folder.mkdir()
            self.assets["outputs"][game+"/scene.png"] = self.digest
        self.stamp = self.folder / "scene-assets.json"
        self.stamp.write_text(json.dumps(self.assets))

    def test_matching_inputs(self):
        route = Route("ebgsb", "test", ((2, "up+left"), (1, ""), (1, "right")), (0, 2, 3))
        self.assertEqual(list(route.steps()), [(0, "up+left", 96), (1, "up+left", 96),
                                               (2, 0, 0), (3, "right", 16)])
        for samples in ((), (-1,), (4,), (2, 2), (3, 2)):
            with self.assertRaises(ValueError):
                list(Route("ebgsb", "bad", route.segments, samples).steps())

    def test_diagnostic(self):
        screen = self.black.copy()
        screen.putpixel((239, 159), (8, 0, 0))
        with self.assertRaisesRegex(ValueError, "pan frame 1820"):
            with Fidelity(self.rom, self.sources) as checks:
                checks.check("pan", 1820, screen, self.black)
        report = json.loads(checks.path.read_text())
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["frames"][0]["bounds"], [239, 159, 240, 160])
        self.assertEqual(report["frames"][0]["first_difference"],
                         dict(x=239, y=159, expected=[0, 0, 0], actual=[8, 0, 0]))
        with Image.open(self.folder / report["frames"][0]["diagnostic"]) as image:
            self.assertEqual(image.size, (720, 160))
        with Fidelity(self.rom, self.sources) as checks:
            checks.check("pan", 1820, self.black, self.black)
        self.assertFalse(list(self.folder.rglob("*.png")))

    def test_previews_are_opt_in(self):
        with patch.dict("os.environ", FIDELITY_PREVIEWS=""):
            with Fidelity(self.rom, self.sources) as checks:
                checks.preview("summary.png", self.black)
        self.assertFalse(list(self.folder.rglob("*.png")))
        with patch.dict("os.environ", FIDELITY_PREVIEWS="1"):
            with Fidelity(self.rom, self.sources) as checks:
                checks.preview("summary.png", self.black)
        self.assertTrue((self.folder / "summary.png").is_file())

    def test_missing_archive_records_failure(self):
        self.archive.unlink()
        checks = Fidelity(self.rom, self.sources)
        with self.assertRaises(FileNotFoundError), checks:
            self.fail("missing references must prevent replay")
        self.assertEqual(json.loads(checks.path.read_text())["status"], "failed")

    def test_coverage_requires_the_exact_capture_set(self):
        checks = Fidelity(self.rom, self.sources)
        # Even identical filenames AND pixel data must be replayed per game.
        checks.select("ebbr")
        checks.check("scene", 0, self.black, "scene.png")
        with self.assertRaisesRegex(ValueError, "ebgsb: uncompared images"):
            checks.verify_coverage()
        checks.select("ebgsb")
        checks.check("scene", 0, self.black, "scene.png")
        checks.verify_coverage()

    def test_event_coverage_cannot_pass_on_images_alone(self):
        checks = Fidelity(self.rom, self.sources)
        for game, _ in self.sources:
            checks.select(game)
            checks.check("scene", 0, self.black, "scene.png")
        key = "ebbr/scene-events.bin"
        (self.folder / key).write_bytes(bytes(72))
        checks.outputs[key] = sha256(bytes(72)).hexdigest()
        with self.assertRaisesRegex(ValueError, "uncompared event traces"):
            checks.verify_coverage()
        row = dict(game="ebbr", scene="scene", fields=1)
        checks.report["event_checks"] = [row]
        with self.assertRaisesRegex(ValueError, "incomplete event trace"):
            checks.verify_coverage()
        row["fields"] = 2
        checks.verify_coverage()
        checks.report["event_checks"].append(row)
        with self.assertRaisesRegex(ValueError, "repeated event trace"):
            checks.verify_coverage()

    def test_wrong_patch_or_route(self):
        with self.assertRaisesRegex(ValueError, "verified patches"):
            Fidelity(self.rom, [("ebbr", b"second"), ("ebgsb", b"first")])
        checks = Fidelity(self.rom, self.sources)
        checks.select("ebbr")
        with self.assertRaisesRegex(ValueError, "cannot run"):
            checks.replay(None, Route("ebgsb", "door", ((1, ""),), (0,)), None)
        with self.assertRaisesRegex(ValueError, "no ebbr source"):
            checks.reference("../ebgsb/scene.png")
        with self.assertRaisesRegex(ValueError, "live reference"):
            checks.check("house", 0, self.black, self.black, live_source="ebgsb")
        with ZipFile(self.archive, "w") as cache:
            cache.writestr(self.digest, b"stale")
        with self.assertRaisesRegex(ValueError, "changed source"):
            checks.reference("scene.png")

    def test_rounding_and_dimensions(self):
        screen = self.black.copy()
        screen.putpixel((1, 1), (0, 8, 8))
        with Fidelity(self.rom, self.sources) as checks:
            checks.select("ebbr")
            self.assertEqual(checks.check("ebbr-roll", 1, screen, "scene.png"), 1)
        self.assertEqual(json.loads(checks.path.read_text())["status"], "passed")
        checks.select("ebgsb")
        with self.assertRaises(ValueError):
            checks.check("ebbr-roll", 1, screen, "scene.png")
        checks.select("ebbr")
        screen.putpixel((1, 1), (0, 8, 16))
        with self.assertRaises(ValueError):
            checks.check("ebbr-roll", 2, screen, "scene.png")
        with self.assertRaises(ValueError):
            checks.check("ebbr-roll", 3, screen.crop((0, 0, 239, 160)), "scene.png")

    def test_route_capture_and_replay_agreement(self):
        route = Route("ebbr", "walk", ((2, "a"), (4, ""), (1, "up+right"), (2, "b")), (2, 6))
        steps = list(route.steps())
        self.assertEqual([t for t, _, _ in steps], [0, 1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual([keys for _, _, keys in steps],
                         [1, 1, 0, 0, 0, 0, 80, 2, 2])
        # Wrong title folder on capture is rejected.
        with TemporaryDirectory() as tmp:
            wrong = Path(tmp) / "ebgsb"
            wrong.mkdir()
            with self.assertRaisesRegex(ValueError, "wrong source title"):
                route.capture(MagicMock(), wrong)
        # Route.capture steps and saves through a mocked emulator.
        emu = MagicMock()
        image = MagicMock()
        emu.image.return_value = image
        image.crop.return_value = MagicMock()
        route.capture(emu, self.folder / "ebbr")
        self.assertEqual([c.args for c in emu.step.call_args_list],
                         [(b,) for _, b, _ in steps])
        self.assertEqual([c.args for c in image.crop.call_args_list],
                         [((8, 32, 248, 192),) for _ in route.samples])
        for tick in route.samples:
            image.crop.return_value.save.assert_any_call(
                self.folder / "ebbr" / f"{route.name}-ref-{tick}.png")
        # Fidelity.replay advances the same input order/ticks via mocks.
        with Fidelity(self.rom, self.sources) as checks:
            checks.select("ebbr")
            for tick in route.samples:
                checks.outputs[f"ebbr/{route.name}-ref-{tick}.png"] = self.digest
            advance = MagicMock()
            gba = MagicMock()
            checks.replay(gba, route, advance)
            self.assertEqual([c.args for c in advance.call_args_list],
                             [(1, 1), (1, 1), (0, 1), (0, 1), (0, 1),
                              (0, 1), (80, 1), (2, 1), (2, 1)])
            # The replay comparisons use the same sample ticks as capture.
            self.assertEqual([r["tick"] for r in checks.results], list(route.samples))
        self.assertEqual(json.loads(checks.path.read_text())["routes"],
                         [dict(game="ebbr", name="walk", segments=[list(s) for s in route.segments])])

    def test_cache_revalidates_inputs_and_generated_bytes(self):
        def generate(path):
            for name in ("ebbr", "ebgsb"):
                path.parent.joinpath(name).mkdir(exist_ok=True)
            for name in ("eb_menu_art.h", "eb_intro_art.h", "eb_onett.h"):
                path.with_name(name).write_bytes(b"derived")
            for name in ("ebbr/intro-timing.txt", "ebgsb/onett-palette-ref.bin",
                         *(key for key in menu_probe.SCENE_REQUIRED if key.endswith("-events.bin")),
                         "ebbr/beginnings-title-0.png", "ebbr/test-ref-1.png",
                         "ebgsb/giygas-title-0.png", "ebgsb/giygas-ref-1.png"):
                (path.parent / name).write_bytes(b"derived")

        with (patch.object(menu_probe, "BUILD", self.folder),
              patch.dict("os.environ", SNES9X_CORE=""),
              patch("tools.emu.frontend.DEFAULT_CORE", str(self.rom)),
              patch("tools.port.reset_contracts.verified_images", return_value=[("test", b"rom")]) as source,
              patch("tools.port.menu_art.menu_header", side_effect=generate) as capture):
            menu_probe.scene_assets()
            menu_probe.scene_assets()
            self.assertEqual(capture.call_count, 1)
            self.archive.write_bytes(b"corrupt")
            menu_probe.scene_assets()
            (self.folder / "eb_intro_art.h").unlink()
            menu_probe.scene_assets()
            source.return_value = [("test", b"other")]
            menu_probe.scene_assets()
            menu_probe.scene_assets(refresh=True)
            self.assertEqual(capture.call_count, 5)
            self.assertEqual(source.call_count, 6)


class SceneAssetCacheTests(unittest.TestCase):
    """Synthetic cache validation: invalid manifests must force recapture."""

    REQUIRED = (
        "eb_menu_art.h", "eb_intro_art.h", "eb_onett.h",
        "ebbr/intro-timing.txt", "ebgsb/onett-palette-ref.bin",
        *(key for key in menu_probe.SCENE_REQUIRED if key.endswith("-events.bin")),
        "ebbr/beginnings-title-0.png", "ebgsb/giygas-title-0.png",
        "ebbr/scene-ref-1.png", "ebgsb/scene-ref-2.png",
    )

    def setUp(self):
        # Keep expected recapture notices out of the test output.
        output = redirect_stdout(StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.core = self.folder / "core.bin"
        self.core.write_bytes(b"core")
        self.source = [("ebbr", b"rom-a"), ("ebgsb", b"rom-b")]
        self.captures = 0

    def generate(self, path):
        self.captures += 1
        for game in ("ebbr", "ebgsb"):
            path.parent.joinpath(game).mkdir(exist_ok=True)
        for name in self.REQUIRED:
            (path.parent / name).write_bytes(b"derived:" + name.encode())

    def scene_assets(self, refresh=False):
        with (patch.object(menu_probe, "BUILD", self.folder),
              patch.dict("os.environ", SNES9X_CORE=""),
              patch("tools.emu.frontend.DEFAULT_CORE", str(self.core)),
              patch("tools.port.reset_contracts.verified_images",
                    side_effect=lambda: list(self.source)),
              patch("tools.port.menu_art.menu_header", side_effect=self.generate)):
            menu_probe.scene_assets(refresh)

    def capture_valid(self):
        self.scene_assets()
        self.assertEqual(self.captures, 1)
        return json.loads((self.folder / "scene-assets.json").read_text())

    def test_valid_cache_reused(self):
        manifest = self.capture_valid()
        for name in self.REQUIRED:
            self.assertIn(name, manifest["outputs"])
        self.assertFalse(list(self.folder.rglob("*.png")))
        with ZipFile(self.folder / FRAME_CACHE) as cache:
            for name in self.REQUIRED:
                if name.endswith(".png"):
                    self.assertEqual(cache.read(manifest["outputs"][name]), b"derived:" + name.encode())
        self.scene_assets()
        self.assertEqual(self.captures, 1)

    def test_loose_cache_migration_is_scoped(self):
        self.generate(self.folder / "eb_menu_art.h")
        outputs = {name: sha256((self.folder / name).read_bytes()).hexdigest()
                   for name in self.REQUIRED}
        keep = self.folder / "ebbr/keep.png"
        keep.write_bytes(b"unrelated")
        modified = self.folder / "ebgsb/scene-ref-2.png"
        modified.write_bytes(b"modified")
        outputs["ebbr/../ebbr/keep.png"] = sha256(keep.read_bytes()).hexdigest()
        (self.folder / "scene-assets.json").write_text(json.dumps(dict(outputs=outputs)))
        self.scene_assets(refresh=True)
        self.assertEqual(set(self.folder.rglob("*.png")), {keep, modified})
        self.assertEqual(modified.read_bytes(), b"modified")
        self.scene_assets()
        self.assertEqual(self.captures, 2)

    def test_failed_capture_discards_images_and_keeps_cache(self):
        self.capture_valid()
        archive = (self.folder / FRAME_CACHE).read_bytes()
        generate = self.generate

        def fail(path):
            generate(path)
            raise ValueError("interrupted")

        with patch.object(self, "generate", side_effect=fail):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                self.scene_assets(refresh=True)
        self.assertFalse(list(self.folder.rglob("*.png")))
        self.assertEqual((self.folder / FRAME_CACHE).read_bytes(), archive)
        self.scene_assets()
        self.assertEqual(self.captures, 2)

    def test_missing_required_file_recaptures(self):
        self.capture_valid()
        for name in (key for key in self.REQUIRED if not key.endswith(".png")):
            with self.subTest(name=name):
                (self.folder / name).unlink()
                before = self.captures
                self.scene_assets()
                self.assertEqual(self.captures, before + 1)

    def test_missing_packed_reference_recaptures(self):
        manifest = self.capture_valid()
        for name in (key for key in self.REQUIRED if key.endswith(".png")):
            with self.subTest(name=name):
                with ZipFile(self.folder / FRAME_CACHE, "w") as cache:
                    for key, digest in manifest["outputs"].items():
                        if key.endswith(".png") and key != name:
                            cache.writestr(digest, b"derived:" + key.encode())
                before = self.captures
                self.scene_assets()
                self.assertEqual(self.captures, before + 1)

    def test_missing_game_scene_entries_recapture(self):
        original = self.capture_valid()
        for game, title in (("ebbr", "beginnings-title-"),
                            ("ebgsb", "giygas-title-")):
            with self.subTest(game=game):
                manifest = json.loads(json.dumps(original))
                dropped = [name for name in manifest["outputs"]
                           if name.startswith(game + "/") and name.endswith(".png")
                           and not Path(name).name.startswith(title)]
                self.assertTrue(dropped)
                for name in dropped:
                    del manifest["outputs"][name]
                (self.folder / "scene-assets.json").write_text(json.dumps(manifest))
                before = self.captures
                self.scene_assets()
                self.assertEqual(self.captures, before + 1)

    def test_altered_or_missing_scene_file_recaptures(self):
        self.capture_valid()
        path = self.folder / FRAME_CACHE
        data = bytearray(path.read_bytes())
        data[0] ^= 1
        path.write_bytes(data)
        before = self.captures
        self.scene_assets()
        self.assertEqual(self.captures, before + 1)
        path.unlink()
        before = self.captures
        self.scene_assets()
        self.assertEqual(self.captures, before + 1)

    def test_malformed_output_paths_recapture(self):
        original = self.capture_valid()
        digest = original["outputs"]["ebbr/scene-ref-1.png"]
        malformed = (
            "/ebbr/evil.png", "ebbr/../evil.png", "../ebbr/evil.png",
            "ebbr/./evil.png", "ebbr//evil.png", "ebbr/sub/evil.png",
            "evil.png", "ebbr\\evil.png", "./ebbr/scene-ref-1.png",
            "eb_menu_art.h/",
        )
        for name in malformed:
            with self.subTest(name=name):
                manifest = json.loads(json.dumps(original))
                manifest["outputs"][name] = digest
                (self.folder / "scene-assets.json").write_text(json.dumps(manifest))
                before = self.captures
                self.scene_assets()
                self.assertEqual(self.captures, before + 1)

    def test_malformed_output_types_recapture(self):
        original = self.capture_valid()

        def with_outputs(change):
            manifest = json.loads(json.dumps(original))
            manifest["outputs"] = change(manifest["outputs"])
            return json.dumps(manifest)

        cases = {
            "manifest list": "[]",
            "manifest string": '"scene"',
            "bad json": "{",
            "outputs list": with_outputs(lambda outputs: []),
            "outputs null": with_outputs(lambda outputs: None),
            "integer digest": with_outputs(
                lambda outputs: {**outputs, "ebbr/scene-ref-1.png": 5}),
            "null digest": with_outputs(
                lambda outputs: {**outputs, "ebbr/scene-ref-1.png": None}),
            "inputs list": json.dumps({**original, "inputs": []}),
            "missing outputs": json.dumps({"inputs": original["inputs"]}),
        }
        for label, text in cases.items():
            with self.subTest(case=label):
                (self.folder / "scene-assets.json").write_text(text)
                before = self.captures
                self.scene_assets()
                self.assertEqual(self.captures, before + 1)


def _gba_span(left, right):
    left = max(0, left - 8)
    right = min(240, right + 1 - 8)
    return (left, right) if left < right else None


def _append_swirl_row(out, mode, entry):
    spans = tuple(entry)
    if mode == 4 and len(spans) == 1:
        spans = (spans[0], (0, 0))
    if mode not in (1, 4) or len(spans) != (1 if mode == 1 else 2):
        raise AssertionError(f"invalid synthetic row for mode {mode}")
    for left, right in spans:
        if not (0 <= left <= 255 and 0 <= right <= 255):
            raise AssertionError("synthetic span out of range")
        out.extend((left, right))


def _swirl_table(mode, rows, forced_per_line=()):
    forced = set(forced_per_line)
    out = bytearray([mode])
    i = 0
    while i < len(rows):
        if i in forced:
            j = i
            while j < len(rows) and j in forced and j - i < 128:
                j += 1
            count = j - i
            out.append(0x80 | (count & 0x7f))
            for entry in rows[i:j]:
                _append_swirl_row(out, mode, entry)
            i = j
        else:
            j = i + 1
            while (j < len(rows) and j not in forced
                   and rows[j] == rows[i] and j - i < 127):
                j += 1
            count = j - i
            out.append(count)
            _append_swirl_row(out, mode, rows[i])
            i = j
    out.append(0)
    return bytes(out)


def _swirl_image(tables):
    if len(tables) != 23:
        raise AssertionError("expected 23 synthetic windows")
    image = bytearray(0x20a0a0)
    pointers = []
    offset = 0x20a0a0
    for table in tables:
        pointers.append(0x40000000 | offset)
        image.extend(table)
        offset += len(table)
    image[0x20a040:0x20a040 + 4*23] = b"".join(
        pointer.to_bytes(4, "little") for pointer in pointers)
    return bytes(image)


def _synthetic_swirl_tables():
    empty = ((0, 0),)
    full = ((4, 250),)
    state = [empty] * 160
    windows = []

    def add(mode, forced=()):
        windows.append((mode, [tuple(entry) for entry in state], set(forced)))

    add(1)
    state[0:32] = [full] * 32
    add(1)
    state[0:16] = [((8, 100),)] * 16
    state[32:48] = [full] * 16
    add(4, range(32, 160))
    state[48:72] = [full] * 24
    state[72:80] = [((100, 100),)] * 8
    add(1)
    state[72:80] = [((16, 130), (100, 196+k)) for k in range(8)]
    state[80:104] = [full] * 24
    add(4, range(104, 112))
    state[104:128] = [full] * 24
    state[128:136] = [((247, 247),)] * 8
    add(4)
    state[72:80] = [((16, 196+k),) for k in range(8)]
    state[128:136] = [((200, 255),)] * 8
    state[136:160] = [full] * 24
    add(1)
    state[0:16] = [full] * 16
    state[72:80] = [full] * 8
    state[80:88] = [((8, 8),)] * 8
    add(1)
    state[80:88] = [full] * 8
    state[88:96] = [((16, 130), (100, 200))] * 8
    add(4)
    state[88:96] = [full] * 8
    state[96:104] = [((247, 247),)] * 8
    add(1)
    state[96:104] = [full] * 8
    state[104:112] = [((4, 100),)] * 8
    add(4)
    state[104:112] = [full] * 8
    state[112:120] = [((200, 255),)] * 8
    add(1)
    state[112:120] = [full] * 8
    state[120:128] = [((100, 100),)] * 8
    add(4)
    state[120:128] = [full] * 8
    state[128:136] = [((0, 10),)] * 8
    add(1)
    state[128:136] = [full] * 8
    state[136:144] = [((200, 100),)] * 8
    add(4)
    state[136:144] = [full] * 8
    state[144:152] = [((247, 247),)] * 8
    add(1)
    state[144:152] = [full] * 8
    state[152:160] = [((8, 8),)] * 8
    add(4)
    state[152:160] = [full] * 8
    state[0:8] = [((4, 100),)] * 8
    add(1)
    state[0:8] = [full] * 8
    state[8:16] = [((16, 130), (100, 200))] * 8
    add(4)
    state[8:16] = [full] * 8
    state[16:24] = [((255, 255),)] * 8
    add(1)
    state[16:24] = [full] * 8
    state[24:32] = [((12, 20),)] * 8
    add(4)
    state[24:32] = [full] * 8
    state[32:40] = [((4, 100),)] * 8
    add(1)
    state[32:40] = [full] * 8
    state = [((0, 255),)] * 160
    add(4)
    if len(windows) != 23:
        raise AssertionError("expected 23 synthetic windows")

    tables, expected = [], []
    for mode, visible, forced in windows:
        rows = [((10, 20),)] * 32 + visible + [((30, 40),)] * 32
        if len(rows) != 224:
            raise AssertionError("expected 224 synthetic rows")
        tables.append(_swirl_table(mode, rows, forced))
        grid = []
        for entry in visible:
            spans = [span for l, r in entry if (span := _gba_span(l, r))]
            grid.append([any(l <= x < r for l, r in spans) for x in range(240)])
        expected.append(grid)
    return tables, expected


class SwirlTests(unittest.TestCase):
    def test_swirl_geometry_and_changes(self):
        tables, expected = _synthetic_swirl_tables()
        self.assertEqual(len(tables), 23)
        self.assertEqual({table[0] for table in tables}, {1, 4})
        image = _swirl_image(tables)
        data = {}
        swirl_objects(image, data)
        changes = data["swirl"]
        starts = data["swirl_starts"]
        self.assertEqual(starts[0], 0)
        self.assertEqual(len(starts), 24)
        self.assertEqual(starts[-1], len(changes))
        self.assertEqual(len(changes) % 2, 0)
        state = [0] * (12 * 64 * 8)
        cleared = False
        for frame in range(23):
            begin, end = starts[frame], starts[frame + 1]
            self.assertLessEqual(end - begin, 2048)
            for i in range(begin, end, 2):
                dest, mask = changes[i], changes[i + 1]
                self.assertTrue(0 <= dest < len(state))
                self.assertTrue(0 <= mask <= 255)
                if state[dest] & ~mask:
                    cleared = True
                state[dest] = mask
            grid = [[False] * 240 for _ in range(160)]
            for y in range(160):
                obj_y = y // 64
                row = y % 8
                tile_y = (y // 8) % 8
                for block in range(30):
                    x = block * 8
                    obj = obj_y * 4 + x // 64
                    tile = tile_y * 8 + (x // 8) % 8
                    mask = state[obj * 512 + tile * 8 + row]
                    for bit in range(8):
                        grid[y][x + bit] = bool(mask & (1 << bit))
            self.assertEqual(grid, expected[frame], f"frame {frame}")
        self.assertTrue(cleared)
        self.assertFalse(any(any(row) for row in expected[0]))
        self.assertTrue(all(all(row) for row in expected[-1]))
        self.assertEqual(data["swirl_bits"], [
            sum(((mask >> i) & 1) << (4 * i) for i in range(4))
            for mask in range(16)])

    def test_swirl_rejects_bad_tables(self):
        tables, _ = _synthetic_swirl_tables()
        cases = {
            "short EBBR window table": tables[:2] + [
                _swirl_table(1, [((0, 0),)] * 223)] + tables[3:],
            "oversized EBBR window table": tables[:2] + [
                _swirl_table(1, [((0, 0),)] * 225)] + tables[3:],
            "unexpected EBBR window transfer mode": tables[:2] + [
                bytes([2]) + tables[2][1:]] + tables[3:],
        }
        for message, bad_tables in cases.items():
            with self.subTest(message=message):
                self.assertEqual(len(bad_tables), 23)
                image = _swirl_image(bad_tables)
                with self.assertRaisesRegex(ValueError, message):
                    swirl_windows(image)
                with self.assertRaisesRegex(ValueError, message):
                    swirl_objects(image, {})


def _stage_resources(folder, sources):
    """Synthetic manifest, frame cache and text reference inside `folder`."""
    black = Image.new("RGB", (240, 160))
    pixels = BytesIO()
    black.save(pixels, format="PNG")
    png = pixels.getvalue()
    text = b"tick 1\ntick 2\n"
    (folder / "ebbr").mkdir(parents=True, exist_ok=True)
    (folder / "ebbr" / "intro-timing.txt").write_bytes(text)
    with ZipFile(folder / FRAME_CACHE, "w") as cache:
        cache.writestr(sha256(png).hexdigest(), png)
    manifest = dict(
        inputs={game: sha256(image).hexdigest() for game, image in sources},
        outputs={"ebbr/scene-ref-1.png": sha256(png).hexdigest(),
                 "ebgsb/scene-ref-1.png": sha256(png).hexdigest(),
                 "ebbr/intro-timing.txt": sha256(text).hexdigest()})
    (folder / "scene-assets.json").write_text(json.dumps(manifest))
    return png, text


def _decoy_resources(folder, sources):
    """A look-alike manifest beside the ROM that must never be read."""
    png = b"decoy png bytes"
    text = b"decoy text\n"
    (folder / "ebbr").mkdir(parents=True, exist_ok=True)
    (folder / "ebbr" / "intro-timing.txt").write_bytes(text)
    with ZipFile(folder / FRAME_CACHE, "w") as cache:
        cache.writestr(sha256(png).hexdigest(), png)
    # Wrong patch digests: reading this copy fails construction outright.
    manifest = dict(
        inputs={game: "0" * 64 for game, _ in sources},
        outputs={"ebbr/scene-ref-1.png": sha256(png).hexdigest(),
                 "ebgsb/scene-ref-1.png": sha256(png).hexdigest(),
                 "ebbr/intro-timing.txt": sha256(text).hexdigest()})
    (folder / "scene-assets.json").write_text(json.dumps(manifest))


class HardwareStageTests(unittest.TestCase):
    """ROM-free staging: hash only the staged bytes, read only resources."""

    def setUp(self):
        # Staging notices belong in the report, not the test output.
        output = redirect_stdout(StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.sources = [("ebbr", b"rom-a"), ("ebgsb", b"rom-b")]
        self.images = dict(self.sources)
        self.roms = self.root / "roms"
        self.roms.mkdir()
        self.resources = self.root / "resources"
        self.png, self.text = _stage_resources(self.resources, self.sources)
        self.manifest = sha256((self.resources / "scene-assets.json").read_bytes()).hexdigest()

    def replay_patch(self):
        # stage() hardcodes the manifest directory from its own MENU_CART.
        return patch("tools.port.hardware_test.MENU_CART",
                     self.resources / "menu-cart.bin")

    def test_fidelity_hashes_only_the_staged_rom(self):
        staged = self.roms / "staged.gba"
        payload = b"\x00synthetic staged cartridge\xff" * 4
        staged.write_bytes(payload)
        other = self.roms / "other.gba"
        other.write_bytes(b"an unrelated synthetic buffer")
        _decoy_resources(self.roms, self.sources)
        with Fidelity(staged, self.sources, resources=self.resources) as checks:
            self.assertEqual(checks.folder, self.resources)
            self.assertEqual(checks.report["sha256"], sha256(payload).hexdigest())
            self.assertNotEqual(checks.report["sha256"],
                                sha256(other.read_bytes()).hexdigest())
            self.assertEqual(checks.report["manifest_sha256"], self.manifest)
            checks.select("ebbr")
            # Both reference kinds resolve from resources, never from the ROM folder.
            self.assertEqual(checks.reference("scene-ref-1.png"), self.png)
            self.assertEqual(checks.reference("intro-timing.txt"), self.text)
        report = json.loads((self.roms / "staged.fidelity.json").read_text())
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["sha256"], sha256(payload).hexdigest())
        self.assertEqual(report["manifest_sha256"], self.manifest)

    def test_fidelity_rejects_changed_reference_bytes(self):
        staged = self.roms / "staged.gba"
        staged.write_bytes(b"synthetic staged cartridge")
        cases = (
            ("packed frame cache",
             lambda: self._rewrite_cache(self.png + b"\x00")),
            ("on-disk text reference",
             lambda: (self.resources / "ebbr" / "intro-timing.txt")
                    .write_bytes(b"tick 1\n")),
        )
        for label, damage in cases:
            with self.subTest(reference=label):
                with (self.resources / FRAME_CACHE).open("rb") as old:
                    cached = old.read()
                damage()
                with self.assertRaisesRegex(ValueError, "changed source reference"):
                    with Fidelity(staged, self.sources, resources=self.resources) as checks:
                        checks.select("ebbr")
                        name = ("scene-ref-1.png" if label.startswith("packed")
                                else "intro-timing.txt")
                        checks.reference(name)
                (self.resources / FRAME_CACHE).write_bytes(cached)
                _stage_resources(self.resources, self.sources)

    def _rewrite_cache(self, content):
        with ZipFile(self.resources / FRAME_CACHE, "w") as cache:
            cache.writestr(sha256(self.png).hexdigest(), content)

    def _prior_artifacts(self, folder):
        folder.mkdir()
        (folder / "TEST.gba").write_bytes(b"prior cartridge image")
        (folder / "TEST.sha256").write_text("prior checksum line\n")
        (folder / "TEST.sav").write_bytes(b"prior save data")
        return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}

    def _assert_preserved(self, folder, before):
        self.assertEqual({p.name: p.read_bytes() for p in sorted(folder.iterdir())}, before)
        self.assertEqual(sorted(before), ["TEST.gba", "TEST.sav", "TEST.sha256"])

    def test_stage_success_publishes_checked_bytes(self):
        folder = self.root / "stage-ok"
        folder.mkdir()
        rom = b"\x00" * 256 + b"synthetic non-game cartridge"
        digest = sha256(rom).hexdigest()
        seen = {}

        def replay(checks, images, staged):
            seen.update(checks=checks, images=images, bytes=staged.read_bytes(),
                        parent=staged.parent)

        with (self.replay_patch(),
              patch("tools.port.hardware_test.replay", side_effect=replay)):
            hardware_test.stage(folder, "TEST.gba", rom, self.images,
                                "hardware-test.fidelity.json")
        self.assertEqual((folder / "TEST.gba").read_bytes(), rom)
        self.assertEqual((folder / "TEST.sha256").read_text(), f"{digest}  TEST.gba\n")
        # No leaked temporary staging folder beside the published cartridge.
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["TEST.gba", "TEST.sha256"])
        self.assertEqual(seen["bytes"], rom)
        self.assertEqual(seen["images"], self.images)
        self.assertNotEqual(seen["parent"], folder)
        self.assertFalse(seen["parent"].exists())
        self.assertEqual(seen["checks"].folder, self.resources)
        self.assertEqual(seen["checks"].report["sha256"], digest)
        report = json.loads((self.resources / "hardware-test.fidelity.json").read_text())
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["sha256"], digest)
        self.assertEqual(report["cartridge"], "TEST.gba")
        self.assertEqual(report["manifest_sha256"], self.manifest)
        self.assertEqual(report["frames"], [])
        self.assertFalse((folder / "hardware-test.fidelity.json").exists())

    def test_stage_replay_exception_preserves_prior_artifacts(self):
        folder = self.root / "stage-replay-error"
        before = self._prior_artifacts(folder)
        rom = b"\xff" * 512

        def boom(checks, images, staged):
            raise RuntimeError("replay failed")

        with (self.replay_patch(),
              patch("tools.port.hardware_test.replay", side_effect=boom)):
            with self.assertRaisesRegex(RuntimeError, "replay failed"):
                hardware_test.stage(folder, "TEST.gba", rom, self.images,
                                    "hardware-test.fidelity.json")
        self._assert_preserved(folder, before)
        report = json.loads((self.resources / "hardware-test.fidelity.json").read_text())
        self.assertEqual(report["status"], "failed")

    def test_stage_mutated_staged_file_preserves_prior_artifacts(self):
        folder = self.root / "stage-mutated"
        before = self._prior_artifacts(folder)
        rom = b"\xff" * 512

        def mutate(checks, images, staged):
            staged.write_bytes(b"mutated staged bytes")

        with (self.replay_patch(),
              patch("tools.port.hardware_test.replay", side_effect=mutate)):
            with self.assertRaisesRegex(ValueError,
                                        "staged cartridge changed during verification"):
                hardware_test.stage(folder, "TEST.gba", rom, self.images,
                                    "hardware-test.fidelity.json")
        self._assert_preserved(folder, before)
        report = json.loads((self.resources / "hardware-test.fidelity.json").read_text())
        self.assertEqual(report["status"], "failed")


if __name__ == "__main__":
    unittest.main()
