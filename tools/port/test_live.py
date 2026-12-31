"""Synthetic live-call regression cases. No source images or emulator required."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.port import check_live as live
from tools.port.routine_probe import ProbeError


class LiveTests(TestCase):
    def test_mirrored_dispatch_requires_exact_handler_and_pointer(self):
        image = bytearray(65536)
        ram = bytearray(8192)
        ram[0x1ffd:] = bytes.fromhex("54 99 80")
        ram[0xa5a:0xa5d] = bytes.fromhex("bb 9f c0")
        image[0x9951:0x9955] = bytes.fromhex("22 9e 9d c0")
        image[0x9d9e:0x9da1] = bytes.fromhex("dc 5a 0a")
        image[0x9fbb:0x9fc8] = bytes.fromhex("b7 80 c8 c8 84 94 eb aa eb 5c 7a 88 c0")
        args = image, ram, 0xc0887a, 0x1ffc, "RTL"
        self.assertEqual(live.caller_site(*args), "$809951")
        for buf, pos in ((ram, 0xa5a), (image, 0x9951), (image, 0x9d9e),
                         (image, 0x9fbb), (image, 0x9fc5)):
            buf[pos] ^= 1
            with self.assertRaises(ProbeError):
                live.caller_site(*args)
            buf[pos] ^= 1

    def test_watch_batches_reserve_anchor_and_linked_pairs_once(self):
        isolated = {str(i): (SimpleNamespace(start=i, end=i+20, exits=()), "", ()) for i in range(12)}
        with (patch.object(live, "MAXWATCH", 9),
              patch.object(live, "linked_entries", return_value={0: (), 1: (), 2: ()})):
            batches = list(live.watch_batches(b"", isolated))
            self.assertEqual([list(b) for b in batches],
                             [["3"], ["4", "5", "6", "7"], ["8", "9", "10", "11"]])
            self.assertEqual(list(live.watch_batches(b"", {})), [{}])
        with (patch.object(live, "MAXWATCH", 4),
              patch.object(live, "linked_entries", return_value={0: (), 1: ()})):
            with self.assertRaisesRegex(ProbeError, "capacity"):
                list(live.watch_batches(b"", isolated))

    def test_multiple_returns_reserve_watches_and_group_shared_suffixes(self):
        probes = {str(i): (SimpleNamespace(start=i, exits=exits), "", ())
                  for i, exits in enumerate(((10,), (11,), (10, 11), (14, 15)))}
        with (patch.object(live, "MAXWATCH", 6),
              patch.object(live, "linked_entries", return_value={})):
            batches = list(live.watch_batches(b"", probes))
            self.assertEqual([set(b) for b in batches], [{"0", "1", "2"}, {"3"}])
        with (patch.object(live, "MAXWATCH", 5),
              patch.object(live, "linked_entries", return_value={})):
            with self.assertRaisesRegex(ProbeError, "shared exits"):
                list(live.watch_batches(b"", probes))

    def test_caller_must_reach_exact_entry(self):
        ram = bytearray(8192)
        image = bytes.fromhex("20 4f 40  22 4f 40 c1")
        ram[0x1ffe:] = b"\x02\x00"
        self.assertEqual(live.caller_site(image, ram, 0xc0404f, 0x1ffd, "RTS"), "$C00000")
        ram[0x1ffd:] = b"\x06\x00\xc0"
        self.assertEqual(live.caller_site(image, ram, 0xc1404f, 0x1ffc, "RTL"), "$C00003")
        with self.assertRaisesRegex(ProbeError, "expected"):
            live.caller_site(image, ram, 0xc0404f, 0x1ffc, "RTL")

    def test_live_pad_preserves_releases_opposites_and_pending(self):
        ram = bytearray(65536)
        cart = Mock()
        cart.call.return_value = 0xffff
        for snes, keys in ((0, 0), (1, 16), (2, 32), (4, 128), (8, 64),
                           (3, 48), (12, 192), (15, 240)):
            ram[0x65:0x67] = bytes((255, snes | 0xf0))
            ram[0x5d9b] = 1
            self.assertEqual(live.linked_result(cart, 0xc0404f, {"a": 0}, ram), (65535,))
            cart.call.assert_called_with("eb_field_direction", keys, 256)
        with self.assertRaisesRegex(ProbeError, "control style"):
            live.linked_result(cart, 0xc0404f, {"a": 1}, ram)

    def run_trace(self, hits, result=6):
        emu = Mock()
        emu.wram = bytearray(65536)
        emu.wram[0x66] = 2
        emu.wram[0x1ff1:0x1ff4] = bytes.fromhex("03 00 c0")
        emu.step.side_effect = [SimpleNamespace(pc=pc) if pc else None for pc in hits]
        emu.regs.side_effect = [
            dict(pbpc=pc, e=False, db=126, p=0, m8=False, x8=False, d=0x1d00, s=0x1ff0,
                 a=0 if pc == 0xc0404f else 6, x=0, y=0) for pc in hits if pc and pc != 1]
        cart = Mock(digest="link")
        cart.call.return_value = result
        routine = SimpleNamespace(start=0xc0404f, end=0xc04116, ret="RTL")
        report = {}
        with (patch.object(live, "field_leaves", return_value=(routine,)),
              patch.object(live, "queue_leaves", return_value=()),
              patch.object(live, "ANCHORS", {"ebbr": (1, 1)}),
              patch.object(live, "REQUIRED", {"ebbr": {0xc0404f: 1}}),
              patch.object(live, "AFTER_ROLL", Mock(game="ebbr", steps=lambda: [(0, "left", 32)])),
              patch.object(live, "BEDROOM", Mock(game="ebbr", steps=lambda: [])),
              patch.object(live, "LAMP", Mock(game="ebbr", steps=lambda: [])),
              patch.object(live, "SWIRL", Mock(game="ebbr", steps=lambda: [])),
              patch.object(live, "BATTLE", Mock(game="ebbr", steps=lambda: [])),
              patch.object(live, "TARGET", Mock(game="ebbr", steps=lambda: []))):
            live.play(emu, "ebbr", bytes.fromhex("22 4f 40 c0"), {}, None, (cart,), report)
        return report

    def test_entry_and_return_can_span_fields(self):
        report = self.run_trace([0xc0404f, None, 0xc04115, 1, None])
        self.assertEqual(report["calls"], {"$C0404F": 1})
        self.assertEqual(report["unobserved"], ["$C06ACA", "$C06B3D"])

    def test_source_timing_and_coverage_are_required(self):
        for inputs, reason in (([1], "expected review"),
                               ([None, None], "missing route anchor"),
                               ([None, 1, None], "expected 1 live calls"),
                               ([None, 1, 0xc0404f, None], "incomplete leaf"),
                               ([None, 1, 0xc04115], "unmatched return"),
                               ([None, 1, 0xc0404f, 0xc0404f], "nested call")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ProbeError, reason):
                self.run_trace(inputs)

    def test_divergence_identifies_input_and_link(self):
        with self.assertRaisesRegex(ProbeError, r"left.*C0404F.*pad.*512.*link.*expected.*6.*got.*2"):
            self.run_trace([None, 1, 0xc0404f, 0xc04115], result=2)
