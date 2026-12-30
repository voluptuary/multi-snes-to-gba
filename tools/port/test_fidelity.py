"""ROM-free regression checks for route playback and scene diagnostics."""
from contextlib import redirect_stdout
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

    def test_matching_inputs(self):
        route = Route("test", ((2, "up+left"), (1, ""), (1, "right")), (0, 2, 3))
        self.assertEqual(list(route.steps()), [(0, "up+left", 96), (1, "up+left", 96),
                                               (2, 0, 0), (3, "right", 16)])
        for samples in ((), (-1,), (4,), (2, 2), (3, 2)):
            with self.assertRaises(ValueError):
                list(Route("bad", route.segments, samples).steps())

    def test_diagnostic(self):
        screen = self.black.copy()
        screen.putpixel((239, 159), (8, 0, 0))
        with self.assertRaisesRegex(ValueError, "pan frame 1820"):
            with Fidelity(self.rom) as checks:
                checks.check("pan", 1820, screen, self.black)
        report = json.loads(checks.path.read_text())
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["frames"][0]["bounds"], [239, 159, 240, 160])
        with Image.open(self.folder / report["frames"][0]["diagnostic"]) as image:
            self.assertEqual(image.size, (720, 160))

    def test_coverage_requires_the_exact_capture_set(self):
        checks = Fidelity(self.rom)
        self.black.save(self.folder / "scene.png")
        stamp = self.folder / "scene-assets.json"
        stamp.write_text(json.dumps({"outputs": {"scene.png": "", "art.h": ""}}))
        with self.assertRaisesRegex(ValueError, "uncompared images"):
            checks.verify_coverage()
        checks.check("scene", 0, self.black, "scene.png")
        checks.verify_coverage()
        stamp.write_text(json.dumps({"outputs": {"other.png": ""}}))
        with self.assertRaisesRegex(ValueError, "stale references"):
            checks.verify_coverage()

    def test_rounding_and_dimensions(self):
        screen = self.black.copy()
        screen.putpixel((1, 1), (0, 8, 8))
        with Fidelity(self.rom) as checks:
            self.assertEqual(checks.check("roll", 1, screen, self.black, 1), 1)
        self.assertEqual(json.loads(checks.path.read_text())["status"], "passed")
        screen.putpixel((1, 1), (0, 8, 16))
        with self.assertRaises(ValueError):
            checks.check("roll", 2, screen, self.black, 1)
        with self.assertRaises(ValueError):
            checks.check("roll", 3, screen, self.black.crop((0, 0, 239, 160)), 1)

    def test_cache_revalidates_inputs_and_generated_bytes(self):
        def generate(path):
            for name in ("eb_menu_art.h", "eb_intro_art.h", "eb_onett.h", "test-ref-1.png"):
                path.with_name(name).write_bytes(b"derived")

        with (patch.object(menu_probe, "BUILD", self.folder),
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
