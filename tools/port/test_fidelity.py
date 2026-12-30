"""ROM-free regression checks for route playback and scene diagnostics."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from tools.port import menu_probe
from tools.port.fidelity import Fidelity, Route
from tools.port.scene_checks import Playback


class PlaybackTests(unittest.TestCase):
    """Mocked playback bus contract: keys once, then exactly N frames."""

    def test_advance_sends_keys_once_before_frames(self):
        gba = MagicMock()
        playback = Playback(gba, MagicMock())
        playback.advance(1, 3)
        gba.gba_keys.assert_called_once_with(1)
        self.assertEqual(gba.gba_frame.call_count, 3)
        playback.advance(0, 10)
        gba.gba_keys.assert_called_with(0)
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
        for game, _ in self.sources:
            folder = self.folder / game
            folder.mkdir()
            path = folder / "scene.png"
            self.black.save(path)
            self.assets["outputs"][game+"/scene.png"] = sha256(path.read_bytes()).hexdigest()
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
        with Image.open(self.folder / report["frames"][0]["diagnostic"]) as image:
            self.assertEqual(image.size, (720, 160))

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
        (self.folder / "ebbr/scene.png").write_bytes(b"stale")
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
        route = Route("ebbr", "walk", ((2, "a"), (4, ""), (1, "right+left"), (2, "b")), (2, 6))
        steps = list(route.steps())
        self.assertEqual([t for t, _, _ in steps], [0, 1, 2, 3, 4, 5, 6, 7, 8])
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
                path = self.folder / "ebbr" / f"{route.name}-ref-{tick}.png"
                self.black.save(path)
                checks.outputs[f"ebbr/{route.name}-ref-{tick}.png"] = \
                    sha256(path.read_bytes()).hexdigest()
            advance = MagicMock()
            gba = MagicMock()
            checks.replay(gba, route, advance)
            self.assertEqual([c.args for c in advance.call_args_list],
                             [(keys, 1) for _, _, keys in steps])
            # The replay comparisons use the same sample ticks as capture.
            self.assertEqual([r["tick"] for r in checks.results], list(route.samples))

    def test_cache_revalidates_inputs_and_generated_bytes(self):
        def generate(path):
            for name in ("eb_menu_art.h", "eb_intro_art.h", "eb_onett.h", "test-ref-1.png"):
                path.with_name(name).write_bytes(b"derived")

        with (patch.object(menu_probe, "BUILD", self.folder),
              patch.dict("os.environ", SNES9X_CORE=""),
              patch("tools.emu.frontend.DEFAULT_CORE", str(self.rom)),
              patch("tools.port.reset_contracts.verified_images", return_value=[("test", b"rom")]) as source,
              patch("tools.port.menu_art.menu_header", side_effect=generate) as capture):
            menu_probe.scene_assets()
            menu_probe.scene_assets()
            self.assertEqual(capture.call_count, 1)
            (self.folder / "test-ref-1.png").write_bytes(b"corrupt")
            menu_probe.scene_assets()
            (self.folder / "eb_intro_art.h").unlink()
            menu_probe.scene_assets()
            source.return_value = [("test", b"other")]
            menu_probe.scene_assets()
            menu_probe.scene_assets(refresh=True)
            self.assertEqual(capture.call_count, 5)
            self.assertEqual(source.call_count, 6)


if __name__ == "__main__":
    unittest.main()
