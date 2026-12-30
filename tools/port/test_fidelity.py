"""ROM-free regression checks for route playback and scene diagnostics."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from tools.port import menu_probe
from tools.port.fidelity import Fidelity, Route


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
