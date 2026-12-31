from itertools import product
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.port.routine_probe import ProbeError, RAM
from tools.port.walk_paths import check_paths, paths


class PathTests(TestCase):
    def test_all_direction_edges_and_releases(self):
        pads = (16, 32, 64, 80, 96, 128, 144, 160)
        for game in ("ebbr", "ebgsb"):
            edges = []
            for route in paths(game):
                self.assertEqual(route.game, game)
                keys = [keys for _, _, keys in route.steps()]
                self.assertEqual(keys, [keys[0]]*8+[keys[8]]*8+[0, 0])
                edges.append((keys[0], keys[8]))
            self.assertCountEqual(edges, product(pads, repeat=2))

    def setUp(self):
        self.emu = Mock(wram=bytearray(65536))
        self.cart = SimpleNamespace(cpu=Mock(), digest="link", call=Mock(return_value=0),
                                    symbols={"intro_collision": 100, "ebbr_objects": 5000})
        self.cart.cpu.mem_read.side_effect = lambda p, n: bytes(n)
        self.report = {}

    def run_check(self):
        check_paths(self.emu, "ebbr", b"state", [self.cart], self.report)

    def test_missing_paths_and_stale_linked_ring(self):
        with patch("tools.port.walk_paths.paths", return_value=[]):
            with self.assertRaisesRegex(ProbeError, "incomplete"):
                self.run_check()
        self.emu.wram[0xe00f] = 9
        with self.assertRaisesRegex(ProbeError, r"intro_collision\+15: expected 9, got 0"):
            self.run_check()
        self.cart.call.assert_not_called()

    def test_first_fractional_divergence_retains_input_and_link(self):
        def advance(buttons):
            if self.emu.step.call_count == 3:
                self.emu.wram[0x9875] = 1

        self.emu.step.side_effect = advance
        with self.assertRaisesRegex(ProbeError, "C0:449B"):
            self.run_check()
        self.cart.cpu.mem_write.assert_called_once_with(RAM, bytes(8))
        self.assertEqual(self.report["walk_paths"]["divergence"],
                         dict(route="left/left", tick=2, keys=32, link="link",
                              expected=(1, 0, 0), actual=(0, 0, 0)))

    def test_two_link_release_return_mismatch_without_reseed(self):
        cart_a = SimpleNamespace(cpu=Mock(), digest="link-a", call=Mock(),
                                 symbols={"intro_collision": 100, "ebbr_objects": 5000})
        cart_b = SimpleNamespace(cpu=Mock(), digest="link-b", call=Mock(),
                                 symbols={"intro_collision": 100, "ebbr_objects": 5000})
        mem_a = bytearray(8)
        mem_b = bytearray(8)

        def wire(cart, mem):
            cart.cpu.mem_read.side_effect = (
                lambda p, n, m=mem: bytes(m[:n]) if p == RAM else bytes(n))
            cart.cpu.mem_write.side_effect = (
                lambda p, data, m=mem: m.__setitem__(slice(0, len(data)), data) if p == RAM else None)

        wire(cart_a, mem_a)
        wire(cart_b, mem_b)

        def good_call(name, *args):
            if name == "eb_field_direction":
                return 0 if args[0] == 0 else args[0]
            if name == "eb_walk_field":
                return 0  # coordinates unchanged, no movement return
            raise AssertionError(name)

        def second_link_call(name, *args):
            if name == "eb_field_direction":
                return 0 if args[0] == 0 else args[0]
            if name == "eb_walk_field":
                direction = args[2]
                # Match first several inputs; on release return moved=1 without changing coords.
                return 1 if direction == 0 else 0
            raise AssertionError(name)

        cart_a.call.side_effect = good_call
        cart_b.call.side_effect = second_link_call

        from tools.port.fidelity import Route
        route = Route("ebbr", "left/left", ((8, "left"), (8, "left"), (2, "")), tuple(range(18)))
        report = {}
        with patch("tools.port.walk_paths.paths", return_value=[route]):
            with self.assertRaisesRegex(ProbeError, r"ebbr link-b \$C0:449B left/left\+16 keys=0"):
                check_paths(self.emu, "ebbr", b"state", [cart_a, cart_b], report)

        # Neither link is reseeded between inputs: only the initial per-route write.
        self.assertEqual(cart_a.cpu.mem_write.call_count, 1)
        self.assertEqual(cart_b.cpu.mem_write.call_count, 1)
        cart_a.cpu.mem_write.assert_called_once_with(RAM, bytes(8))
        cart_b.cpu.mem_write.assert_called_once_with(RAM, bytes(8))
        self.assertEqual(report["walk_paths"]["divergence"],
                         dict(route="left/left", tick=16, keys=0, link="link-b",
                              expected=(0, 0, 0), actual=(0, 0, 1)))
