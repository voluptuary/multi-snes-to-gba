"""No account or emulator access. Real source/Thumb controls are part of --preflight."""
import json
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.port import engineering_queue as queue
from tools.port import engineering_rules as rules
from tools.port import routine_workers as workers


class Expressions(TestCase):
    def test_reject_code_and_unknown_names(self):
        for text in ("a()", "a.foo", "a[0]", "1 << x", "a >> 32", "a**2", "a//2",
                     "(a := 0)", "not_a", "a; return", "0xfffffffff", "a\n#define A"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                rules.expression(text, rules.REGS)
        self.assertEqual(rules.expression("a & 255", rules.REGS), "(a & 255u)")

    def test_dynamic_index_and_disjoint_ranges(self):
        def recognize(offset):
            return rules.recognize(1, ((1, "STZ", "absx", 0x8000), (4, "STA", "abs", offset),
                                       (7, "RTL", "imp", 0)), False)
        self.assertIsNone(recognize(0x8020))
        self.assertIsNone(recognize(0x1ffe))
        self.assertEqual(recognize(0x8021).index, "x")

    def test_mixed_width_fill_requires_exact_loop(self):
        insns = (("REP", "imm8", 49), ("LDX", "immx", 0), ("BRA", "rel8", 8),
                 ("SEP", "imm8", 32), ("LDA", "immm", 255), ("STA", "absx", 0x467e),
                 ("INX", "imp", 0), ("CPX", "immx", 896), ("BCC", "rel8", 243),
                 ("REP", "imm8", 32), ("RTL", "imp", 0))
        code = tuple((pc, *ins) for pc, ins in zip((0, 2, 5, 7, 9, 11, 14, 15, 18, 20, 22), insns))
        self.assertEqual(rules.recognize(0, code, False).fill, (0x467e, 896, 255))
        for row, value in ((2, 7), (5, 0xff00), (7, 0), (8, 242)):
            broken = list(code)
            broken[row] = (*code[row][:3], value)
            self.assertIsNone(rules.recognize(0, tuple(broken), False))


class Scheduler(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        with patch.object(workers, "discover_routes"):
            workers.setup(self.db, None)
        self.db.executemany("insert into models(model) values(?)",
                            [(m,) for m in workers.FREE+workers.GPT+workers.CODEX])
        self.db.execute("update models set until=9999999999 where model like 'opencode/%'")
        self.rule = rules.Rule(123, "RTL", False, (), words=((8192, True),), index="x")
        self.answer = json.dumps(dict(a="a", x="x", y="y", p="p", w0="0"))
        self.job = Mock(return_value=("verified", (True, (15, "digest", []))))
        self.report = Mock()

    def start(self):
        candidates = {game: {123: self.rule} for game in ("ebbr", "ebgsb")}
        return queue.Engineering(self.db, "ref", dict(ebbr=b"1", ebgsb=b"2"), candidates,
                                 lambda _: TemporaryDirectory(), self.job, Mock(), self.report)

    def test_routes_retry_and_shared_cap(self):
        self.assertEqual(workers.choose(self.db, "compiler", 123, 100), (workers.GPT[0], 0))
        self.assertEqual(workers.choose(self.db, "hardware", 123, 100), (workers.CODEX[0], 0))
        self.db.execute("update models set until=200 where model like 'openai/%'")
        self.assertEqual(workers.choose(self.db, "compiler", 123, 100), (workers.CODEX[0], 0))
        self.db.execute("insert into calls values(?,'hardware',123,99,'failed')", (workers.CODEX[0],))
        self.assertEqual(workers.choose(self.db, "hardware", 123, 100), (workers.CODEX[1], 0))
        self.db.execute("update models set until=0 where model like 'opencode/%'")
        self.assertIn(workers.choose(self.db, "compiler", 123, 100)[0], workers.FREE)

    @patch.object(queue, "publish", return_value="local")
    @patch.object(workers, "proposal")
    def test_resume_after_response_no_second_charge(self, proposal, publish):
        proposal.return_value = "answer", self.answer
        self.start().turn()
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("verifying",))
        run = self.start()
        run.turn()
        self.assertEqual(run.turn(), (False, 0))
        proposal.assert_called_once()
        publish.assert_called_once()
        self.assertEqual(self.job.call_count, 2)
        self.assertEqual(self.db.execute("select cases,revision from engineering").fetchone(), (30, "local"))
        self.db.execute("delete from engineering")
        run = self.start()
        run.turn()
        run.turn()
        self.assertEqual(self.job.call_count, 4)
        proposal.assert_called_once()

    @patch.object(queue, "publish")
    @patch.object(workers, "proposal")
    def test_second_title_mismatch_or_infrastructure_failure_never_publishes(self, proposal, publish):
        proposal.return_value = "answer", self.answer
        self.job.side_effect = [("verified", (True, (10, "digest", []))),
                                ("verified", (False, "expected 1, got 0")), ("timeout", "deadline")]
        run = self.start()
        run.turn()
        run.turn()
        self.assertEqual(self.db.execute("select status,cases from engineering").fetchone(), ("pending", 0))
        run.turn()
        self.assertIn("expected 1", proposal.call_args.args[-1])
        with self.assertRaisesRegex(RuntimeError, "infrastructure"):
            run.turn()
        publish.assert_not_called()

    @patch.object(workers, "proposal", return_value=("limit", 300))
    def test_quota_is_not_a_failed_attempt(self, proposal):
        run = self.start()
        run.turn()
        run.turn()
        self.assertEqual(proposal.call_args.args[1], workers.CODEX[0])
        self.assertGreater(run.turn()[1], 0)
        self.assertEqual(self.db.execute("select distinct outcome from calls").fetchall(), [("limit",)])
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("pending",))
