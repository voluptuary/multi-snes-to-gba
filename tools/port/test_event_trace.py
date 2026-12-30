"""Synthetic SNES and GBA layouts for field-by-field event comparisons."""
from struct import pack_into
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tools.port.event_trace import RECORD, capture_steps, event_observer, native_event, source_event
from tools.port.fidelity import Route


class EventTests(TestCase):
    def setUp(self):
        self.ram = bytearray(65536)
        self.field = bytearray(32)
        self.queue = bytearray(32)
        self.address = 0x03000100
        pack_into("<I", self.field, 0, 0x03007640)
        for i in range(4):
            kind, script = 0x120+i, 0xff123450+i
            pack_into("<HI", self.ram, 0x5dea+i*6, kind, script)
            pack_into("<I", self.queue, 4*i, script)
            pack_into("<H", self.queue, 16+2*i, kind)
        for i, p in enumerate((0x5e02, 0x5e04, 0x5dc0, 0x5d9a)):
            pack_into("<H", self.ram, p, i+1)
            pack_into("<H", self.queue, 24+2*i, i+1)
        pack_into("<H", self.field, 12, 0xa001)
        pack_into("<H", self.ram, 0x5dc2, 0xa001)

    def gba_block(self, addr, size, dst):
        self.assertEqual(size, 32)
        dst[:] = {self.address: self.field, 0x03007640: self.queue}[addr]

    def test_independent_flags_and_queue_layout(self):
        for flag, offset in ((517, 28), (828, 30)):
            self.ram[0x9c08+(flag-1)//8] = 1 << ((flag-1) & 7)
            self.field[offset] = 1
            for game in ("ebbr", "ebgsb"):
                self.assertEqual(native_event(game, self, self.address), source_event(game, self.ram))
        self.assertEqual(RECORD.unpack(source_event("ebbr", self.ram))[-6:], (1, 2, 3, 4, 0xa001, 1))

    def test_queue_pointer_is_checked_before_access(self):
        for pointer in (0, 0x03000002, 0x03007fe4, 0x08000000):
            pack_into("<I", self.field, 0, pointer)
            with self.assertRaisesRegex(ValueError, "invalid IWRAM"):
                native_event("ebgsb", self, self.address)

    def test_capture_records_effect_of_current_input(self):
        route = Route("ebbr", "contact", ((1, "left"), (1, "")), (0,))
        emu = SimpleNamespace(wram=self.ram)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "ebbr"
            folder.mkdir()
            dest = folder / "contact-events.bin"
            with self.assertRaisesRegex(ValueError, "wrong source title"):
                list(capture_steps(route, emu, folder.parent / "ebgsb"))
            for _, _, keys in capture_steps(route, emu, folder):
                self.assertFalse(dest.exists())
                pack_into("<H", self.ram, 0x5d9a, keys)
            self.assertEqual([r[11] for r in RECORD.iter_unpack(dest.read_bytes())], [32, 0])

    @patch("tools.port.event_trace.event_address", return_value=0x03000100)
    def test_first_mismatch_is_not_skipped(self, _):
        route = Route("ebgsb", "test", ((2, "left"),), (1,))
        data = source_event("ebgsb", self.ram)
        checks = SimpleNamespace(game="ebgsb", report={}, reference=lambda _: data*2)
        compare = event_observer(self, checks, route, None)
        with self.assertRaisesRegex(ValueError, "nonconsecutive"):
            compare(1, 32)
        compare(0, 32)
        self.queue[19] = 0
        with self.assertRaisesRegex(ValueError, "kind1"):
            compare(1, 32)
        self.assertEqual(checks.report["event_checks"][0]["divergence"],
                         dict(tick=1, keys=32, field="kind1", expected=0x121, actual=0x21))
        checks.reference = lambda _: data
        with self.assertRaisesRegex(ValueError, "invalid event reference"):
            event_observer(self, checks, route, None)
