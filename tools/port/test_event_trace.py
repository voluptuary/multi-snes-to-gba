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

    def seed_distinct(self):
        """Four interleaved records with distinct nonzero high/low script halves and kinds."""
        ram = bytearray(65536)
        field = bytearray(32)
        queue = bytearray(32)
        pack_into("<I", field, 0, 0x03007640)
        scripts = [0x11223344, 0x55667788, 0x99AABBCC, 0xDDEEFF12]
        kinds = [0x1357, 0x2468, 0x9ABC, 0xDEF1]
        for i, (kind, script) in enumerate(zip(kinds, scripts)):
            assert (script >> 16) & 0xFFFF and script & 0xFFFF
            assert len({s >> 16 for s in scripts}) == 4
            assert len({s & 0xFFFF for s in scripts}) == 4
            assert kind
            pack_into("<HI", ram, 0x5dea+i*6, kind, script)
            pack_into("<I", queue, 4*i, script)
            pack_into("<H", queue, 16+2*i, kind)
        words = [0x1020, 0x3040, 0x5060, 0x7080]  # read, write, current, pending
        for value, p, qoff in zip(words, (0x5e02, 0x5e04, 0x5dc0, 0x5d9a), (24, 26, 28, 30)):
            pack_into("<H", ram, p, value)
            pack_into("<H", queue, qoff, value)
        pack_into("<H", ram, 0x5dc2, 0xBEEF)
        pack_into("<H", field, 12, 0xBEEF)
        return ram, field, queue

    def native_event_for(self, game, field, queue, address=0x03000100):
        ns = SimpleNamespace(gba_block=lambda addr, size, dst: dst.__setitem__(slice(None),
            {address: field, 0x03007640: queue}[addr][:size]))
        return native_event(game, ns, address)

    def gba_block(self, addr, size, dst):
        self.assertEqual(size, 32)
        dst[:] = {self.address: self.field, 0x03007640: self.queue}[addr]

    def test_flip_every_projected_field_reports_first_divergence(self):
        """Each of the 14 fields flips independently on native side for both games."""
        from tools.port.event_trace import FIELDS

        def mutate(name, game, field, queue):
            if name.startswith("script"):
                i = int(name[-1]); off, buf = 4 * i, queue
            elif name.startswith("kind"):
                i = int(name[-1]); off, buf = 16 + 2 * i, queue
            elif name == "read":
                off, buf = 24, queue
            elif name == "write":
                off, buf = 26, queue
            elif name == "current":
                off, buf = 28, queue
            elif name == "pending":
                off, buf = 30, queue
            elif name == "door_active":
                off, buf = 12, field
            elif name == "event_flag":
                off, buf = (30 if game == "ebbr" else 28), field
            else:
                raise AssertionError(name)
            buf[off] ^= 0x01
            return off

        for game in ("ebbr", "ebgsb"):
            for field_name in FIELDS:
                ram, field, queue = self.seed_distinct()
                # set matching flags on both sides so baseline matches
                for g, off in (("ebgsb", 28), ("ebbr", 30)):
                    flag = 517 if g == "ebgsb" else 828
                    bit = 1 << ((flag - 1) & 7)
                    ram[0x9c08 + (flag - 1) // 8] |= bit
                    pack_into("<H", field, off, 1)
                gba = SimpleNamespace(gba_block=lambda addr, size, dst, f=field, q=queue:
                    dst.__setitem__(slice(None), {self.address: f, 0x03007640: q}[addr][:size]))
                # sanity: baseline matches
                self.assertEqual(native_event(game, gba, self.address), source_event(game, ram))

                mutate(field_name, game, field, queue)
                route = Route(game, "contact", ((2, "left"),), (0,))
                data = source_event(game, ram)
                checks = SimpleNamespace(game=game, report={}, reference=lambda _: data * 2)
                with patch("tools.port.event_trace.event_address", return_value=self.address):
                    compare = event_observer(gba, checks, route, None)
                with self.assertRaises(ValueError) as ctx:
                    compare(0, 99)
                msg = str(ctx.exception)
                self.assertIn(field_name, msg)
                self.assertIn("contact+0", msg)
                self.assertIn("keys=99", msg)
                div = checks.report["event_checks"][0]["divergence"]
                self.assertEqual(div["tick"], 0)
                self.assertEqual(div["keys"], 99)
                self.assertEqual(div["field"], field_name)
                expected_record = RECORD.unpack(data)
                actual_record = RECORD.unpack(native_event(game, gba, self.address))
                idx = FIELDS.index(field_name)
                self.assertEqual(div["expected"], expected_record[idx])
                self.assertEqual(div["actual"], actual_record[idx])
                self.assertNotEqual(div["expected"], div["actual"])
                # count must not advance on mismatch
                self.assertEqual(checks.report["event_checks"][0]["fields"], 0)

        # Prove changing the unselected title's flag alone cannot affect a match.
        for game, other_off in (("ebbr", 28), ("ebgsb", 30)):
            ram, field, queue = self.seed_distinct()
            for g, off in (("ebgsb", 28), ("ebbr", 30)):
                flag = 517 if g == "ebgsb" else 828
                bit = 1 << ((flag - 1) & 7)
                ram[0x9c08 + (flag - 1) // 8] |= bit
                pack_into("<H", field, off, 1)
            # flip the OTHER game's flag only on native side; selected game's flag still matches.
            pack_into("<H", field, other_off, 0)
            gba = SimpleNamespace(gba_block=lambda addr, size, dst, f=field, q=queue:
                dst.__setitem__(slice(None), {self.address: f, 0x03007640: q}[addr][:size]))
            self.assertEqual(native_event(game, gba, self.address), source_event(game, ram))
            other = "ebgsb" if game == "ebbr" else "ebbr"
            self.assertNotEqual(native_event(other, gba, self.address), source_event(other, ram))

    def test_invalid_references_and_ticks_do_not_advance(self):
        ram, field, queue = self.seed_distinct()
        for g, off in (("ebgsb", 28), ("ebbr", 30)):
            flag = 517 if g == "ebgsb" else 828
            bit = 1 << ((flag - 1) & 7)
            ram[0x9c08 + (flag - 1) // 8] |= bit
            pack_into("<H", field, off, 1)
        gba = SimpleNamespace(gba_block=lambda addr, size, dst, f=field, q=queue:
            dst.__setitem__(slice(None), {self.address: f, 0x03007640: q}[addr][:size]))
        data = source_event("ebgsb", ram)
        route = Route("ebgsb", "contact", ((2, "left"),), (0,))

        def make_checks(game="ebgsb", ref=data * 2):
            return SimpleNamespace(game=game, report={}, reference=lambda _: ref)

        # wrong-title reference (observer)
        with patch("tools.port.event_trace.event_address", return_value=self.address):
            with self.assertRaisesRegex(ValueError, "invalid event reference"):
                event_observer(gba, make_checks(game="ebbr"), route, None)

        # empty reference (zero-length data for a nonzero route)
        with patch("tools.port.event_trace.event_address", return_value=self.address):
            with self.assertRaisesRegex(ValueError, "invalid event reference"):
                event_observer(gba, make_checks(ref=b""), route, None)

        # truncated reference
        with patch("tools.port.event_trace.event_address", return_value=self.address):
            with self.assertRaisesRegex(ValueError, "invalid event reference"):
                event_observer(gba, make_checks(ref=data[:RECORD.size - 1]), route, None)

        # overlong reference
        with patch("tools.port.event_trace.event_address", return_value=self.address):
            with self.assertRaisesRegex(ValueError, "invalid event reference"):
                event_observer(gba, make_checks(ref=data * 3), route, None)

        # zero-length route/empty stream
        empty_route = Route("ebgsb", "empty", ((1, "left"),), (0,))
        with patch("tools.port.event_trace.event_address", return_value=self.address):
            with self.assertRaisesRegex(ValueError, "invalid event reference"):
                event_observer(gba, make_checks(ref=b""), empty_route, None)

        # repeated and out-of-order ticks, and attempt beyond last field
        checks = make_checks(ref=data * 2)
        with patch("tools.port.event_trace.event_address", return_value=self.address):
            compare = event_observer(gba, checks, route, None)
        compare(0, 32)
        self.assertEqual(checks.report["event_checks"][0]["fields"], 1)
        # repeated tick
        with self.assertRaisesRegex(ValueError, "nonconsecutive"):
            compare(0, 32)
        self.assertEqual(checks.report["event_checks"][0]["fields"], 1)
        # out-of-order (skip ahead)
        with self.assertRaisesRegex(ValueError, "nonconsecutive"):
            compare(2, 32)  # beyond last field (length is 2, valid 0,1; 2 is beyond)
        self.assertEqual(checks.report["event_checks"][0]["fields"], 1)
        # still can complete normally after invalid attempts
        compare(1, 64)
        self.assertEqual(checks.report["event_checks"][0]["fields"], 2)

        # attempt beyond last field on fresh observer (length 1)
        one_route = Route("ebgsb", "one", ((1, "left"),), (0,))
        checks2 = make_checks(ref=data)
        with patch("tools.port.event_trace.event_address", return_value=self.address):
            compare2 = event_observer(gba, checks2, one_route, None)
        with self.assertRaisesRegex(ValueError, "nonconsecutive"):
            compare2(1, 0)  # length 1 => only tick 0 valid
        self.assertEqual(checks2.report["event_checks"][0]["fields"], 0)

        # wrong-title capture (temporary synthetic data only)
        emu = SimpleNamespace(wram=ram)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "ebgsb"
            folder.mkdir()
            with self.assertRaisesRegex(ValueError, "wrong source title"):
                list(capture_steps(Route("ebbr", "contact", ((1, "left"),), (0,)), emu, folder))

        # truncated capture: missing field after steps (simulate by not yielding enough)
        # capture_steps itself detects incomplete capture
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "ebgsb"
            folder.mkdir()
            bad = Route("ebgsb", "contact", ((2, "left"),), (0,))
            # consume only first yielded step by breaking early, leaving capture incomplete
            gen = capture_steps(bad, emu, folder)
            next(gen)
            gen.close()
            dest = folder / "contact-events.bin"
            # file was never written because we broke before completion
            self.assertFalse(dest.exists())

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
