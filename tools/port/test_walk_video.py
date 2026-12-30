from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from PIL import Image

from tools.port import check_walk_video as video
from tools.port.fidelity import Route


class WalkVideoTests(TestCase):
    def setUp(self):
        self.gba = Mock()
        self.advance = Mock()
        self.state = bytes(32)
        self.checks = SimpleNamespace(game="ebgsb", report={"walk_video": {}}, check=Mock(),
                                      starts={"ebgsb": (self.gba, self.state, self.advance)})
        self.emu = Mock()
        self.emu.save_state.return_value = b"source"
        self.anchor = SimpleNamespace(pc=0xc1ff2a)
        self.emu.step.side_effect = [None]*200+[self.anchor, None, None]
        self.enterContext(patch.object(video, "ANCHORS", {"ebgsb": (self.anchor.pc, 200)}))

    def test_early_or_missing_anchor_cannot_start_branches(self):
        for hits in ([self.anchor], [None]*201):
            self.emu.step.side_effect = hits
            with self.assertRaisesRegex(ValueError, "anchor|review"):
                video.WalkFidelity.compare_branches(self.checks, self.emu)
            self.gba.gba_restore.assert_not_called()
            self.advance.assert_not_called()

    def test_restore_failure_prevents_any_comparison(self):
        self.gba.gba_restore.return_value = 0
        with self.assertRaisesRegex(ValueError, "restore mGBA"):
            video.WalkFidelity.compare_branches(self.checks, self.emu)
        self.emu.load_state.assert_called_once_with(b"source")
        self.gba.gba_restore.assert_called_once_with(self.state, len(self.state))
        self.checks.check.assert_not_called()
        self.advance.assert_not_called()

    def test_input_clock_crop_and_duplicate_route(self):
        frame = Image.new("RGB", (256, 224))
        frame.putpixel((8, 32), (16, 32, 64))
        frame.putpixel((247, 191), (8, 0, 0))
        self.emu.image.return_value = frame
        route = Route("ebgsb", "test", ((1, "up+right"), (1, "")), (0, 1))
        with (patch.object(video, "paths", return_value=[route, route]),
              patch.object(video, "picture", return_value="native"),
              self.assertRaisesRegex(ValueError, "unexpected walk branch")):
            video.WalkFidelity.compare_branches(self.checks, self.emu)
        self.assertEqual(self.emu.step.call_args_list, [call(0)]*200+[call("a"), call("up+right"), call(0)])
        self.emu.run.assert_called_once_with(3951, 0)
        self.assertEqual(self.advance.call_args_list, [call(80, 1), call(0, 1)])
        self.assertEqual(self.checks.check.call_count, 2)
        for tick, observed in enumerate(self.checks.check.call_args_list):
            self.assertEqual(observed.args[:3], ("walk/test", tick, "native"))
            self.assertEqual(observed.kwargs, {"live_source": "ebgsb"})
            crop = observed.args[3]
            self.assertEqual(crop.size, (240, 160))
            self.assertEqual(crop.getpixel((0, 0)), (16, 32, 64))
            self.assertEqual(crop.getpixel((239, 159)), (8, 0, 0))
