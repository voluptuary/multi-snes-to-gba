"""No account or emulator access. Real source/Thumb controls are part of --preflight."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.port import engineering_queue as queue
from tools.port import engineering_rules as rules
from tools.port import routine_workers as workers


class Expressions(TestCase):
    def test_packed_byte_runs_keep_guard_and_width(self):
        code = tuple((i*3, "STZ", "absx", 16+i) for i in range(5)) + ((15, "RTL", "imp", 0),)
        rule = rules.recognize(0, code, True)
        self.assertTrue(rule.exit_m8)
        self.assertEqual(rule.words, ((16, True), (18, True), (20, True)))
        self.assertEqual(rule.local_answer()["w2"], "w2&65280")
        self.assertIsNone(rules.recognize(0, code, False))
        self.assertIsNone(rules.recognize(0, code[:2]+code[3:], True))

    def test_packed_immediate_pair_preserves_b_and_sets_nz(self):
        seq = (("SEP","imm8",32), ("LDA","immm",1), ("STA","abs",8192),
               ("LDA","immm",0), ("ORA","immm",128), ("STA","abs",8193),
               ("REP","imm8",32), ("RTL","imp",0))
        rule = rules.recognize(0, tuple((i,*ins) for i,ins in enumerate(seq)), False)
        self.assertFalse(rule.exit_m8)
        self.assertEqual(rule.local_answer(), dict(a="(a&65280)|128", x="x", y="y",
                                                   p="(p&65)|128", w0="32769"))

    def test_direct_page_and_indexed_contracts(self):
        rule = rules.recognize(0, ((0, "REP", "imm8", 16), (2, "LDA", "dp", 14),
                                   (4, "STA", "abs", 133), (7, "RTL", "imp", 0)), False)
        self.assertEqual(rule.words, ((rules.PROBE_D+14, False), (133, False)))
        code = ((0, "LDA", "absx", 0x9000), (3, "STA", "absx", 0x9002), (6, "RTL", "imp", 0))
        self.assertEqual(len(rules.recognize(0, code, False).words), 2)
        self.assertIsNone(rules.recognize(0, (code[0], (3, "STA", "absx", 0x9001), code[2]), False))
        self.assertIsNone(rules.recognize(0, ((0, "LDA", "dpindl", 14), code[2]), False))

    def test_countdown_requires_exact_direct_page_and_return_edge(self):
        code = ((0, "REP", "imm8", 48), (2, "LDA", "dp", 123), (4, "BEQ", "rel8", 42),
                (6, "AND", "immm", 16384), (9, "BEQ", "rel8", 37), (11, "DEC", "dp", 129),
                (13, "BNE", "rel8", 43), (58, "RTS", "imp", 0))
        rule = rules.recognize(0, code, True)
        self.assertTrue(rule.countdown)
        self.assertEqual(rule.words, ((rules.PROBE_D+123, False), (rules.PROBE_D+129, False)))
        self.assertIsNone(rules.recognize(0, code, False))
        for index in range(7):
            changed = list(code)
            changed[index] = (*code[index][:3], code[index][3]+1)
            self.assertIsNone(rules.recognize(0, tuple(changed), True))

    def test_reject_code_and_unknown_names(self):
        for text in ("a()", "a.foo", "a[0]", "1 << x", "a >> 32", "a**2", "a//2",
                     "(a := 0)", "not_a", "a; return", "0xfffffffff", "a\n#define A"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                rules.expression(text, rules.REGS)
        self.assertEqual(rules.expression("a & 255", rules.REGS), "(a & 255u)")

    def test_negative_control_complements_every_output(self):
        rule = rules.Rule(123, "RTL", False, (), words=((8192, True),), index="x")
        answer = dict(a="a", x="x", y="y", p="p", w0="0")
        negative = rule.negative(json.dumps(answer))
        self.assertIn("(a ^ 65535u)", negative)
        self.assertIn("(x ^ 65535u)", negative)
        self.assertIn("(y ^ 65535u)", negative)
        self.assertIn("(p ^ 65535u)", negative)
        self.assertIn("(0u ^ 65535u)", negative)

    def test_index_limit_matches_sampled_range(self):
        self.assertIsNone(rules.Rule(1, "RTL", False, ()).index_limit)
        self.assertEqual(rules.Rule(1, "RTL", False, (), index="a*2").index_limit, 15)
        self.assertEqual(rules.Rule(1, "RTL", False, (), index="a").index_limit, 31)
        self.assertEqual(rules.Rule(1, "RTL", False, (), index="x").index_limit, 31)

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


class Publishing(TestCase):
    def test_publish_only_trusted_blobs(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)

            def git(*args, cwd=None, data=None):
                return subprocess.check_output(["git", *args], cwd=cwd or folder,
                                               input=data, text=True).strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            (folder / "keep.txt").write_text("keep\n")
            git("add", "keep.txt")
            git("commit", "-qm", "base")
            parent = git("rev-parse", "HEAD")
            ref = "refs/heads/published"
            git("update-ref", ref, parent)
            (folder / "worker.c").write_text("malicious worker file\n")
            rule = rules.Rule(0xc09907, "RTL", False, (), words=((0x8100, True),), index="a*2")
            code = "uint16_t rule_c09907(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)\n{\n}\n"
            revision = queue.publish(git, folder, parent, ref, rule, code, ("ebbr", "ebgsb"),
                                     {"ebbr": {"cases": 15}})
            names = subprocess.check_output(["git", "ls-tree", "-r", "--name-only", revision],
                                            cwd=folder, text=True).splitlines()
            self.assertEqual(set(names), {
                "keep.txt",
                "port/probes/engineering/compiler_c09907_ebbr_ebgsb.c",
                "port/probes/engineering/compiler_c09907_ebbr_ebgsb.json",
            })
            self.assertNotIn(b"malicious", subprocess.check_output(["git", "show", revision],
                                                                    cwd=folder))
            tree = subprocess.check_output(["git", "show", revision + ":port/probes/engineering/"
                                            "compiler_c09907_ebbr_ebgsb.json"], cwd=folder, text=True)
            metadata = json.loads(tree)
            self.assertEqual((metadata["index"], metadata["index_max"],
                              metadata["index_offset_max"]), ("a*2", 15, 30))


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
        self.job = Mock(return_value=("verified", (True, (15, "digest", [], "negative control mismatch"))))
        self.report = Mock()

    def start(self):
        candidates = {game: {123: self.rule} for game in ("ebbr", "ebgsb")}
        return queue.Engineering(self.db, "ref", dict(ebbr=b"1", ebgsb=b"2"), candidates,
                                 lambda _: TemporaryDirectory(), self.job, Mock(), self.report)

    def test_routes_retry_and_shared_cap(self):
        self.assertEqual(workers.choose(self.db, "compiler", 123, 100), (workers.GPT[0], 0))
        self.assertEqual(workers.choose(self.db, "hardware", 123, 100), (workers.GPT[0], 0))
        self.db.execute("update models set until=200 where model like 'openai/%'")
        self.assertEqual(workers.choose(self.db, "compiler", 123, 100), (workers.CODEX[0], 0))
        self.db.execute("insert into calls values(?,'hardware',123,99,'failed')", (workers.CODEX[0],))
        self.assertEqual(workers.choose(self.db, "hardware", 123, 100), (workers.CODEX[1], 0))
        self.db.execute("update models set until=0 where model like 'opencode/%'")
        self.assertIn(workers.choose(self.db, "compiler", 123, 100)[0], workers.FREE)

    def test_two_reserved_providers_overlap(self):
        from threading import Barrier
        from dataclasses import replace
        barrier = Barrier(2, timeout=5)
        candidates = {"ebbr": {a: replace(self.rule, start=a) for a in (123, 124, 125)}}
        run = queue.Engineering(self.db, "ref", {"ebbr": b"1"}, candidates,
                                lambda _: TemporaryDirectory(), self.job, Mock(), self.report)
        def answer(*args):
            barrier.wait()
            return "answer", self.answer
        with patch.object(workers, "proposal", side_effect=answer) as proposal:
            self.assertEqual(run.turn(), (True, 0))
        self.assertEqual({c.args[1] for c in proposal.call_args_list}, {workers.GPT[0], workers.CODEX[0]})
        self.assertEqual(self.db.execute("select count(*) from calls").fetchone(), (2,))

    @patch.object(queue, "publish", return_value="local")
    @patch.object(workers, "proposal")
    def test_resume_after_response_no_second_charge(self, proposal, publish):
        proposal.return_value = "answer", self.answer
        self.start().turn()
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("verifying",))
        run = self.start()
        self.assertFalse(run.accepted)
        run.turn()
        self.assertTrue(run.accepted)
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

    @patch.object(queue, "publish", return_value="local")
    @patch.object(workers, "proposal", return_value=("answer", None))
    def test_settle_verifies_answer_without_another_request(self, proposal, publish):
        proposal.return_value = "answer", self.answer
        run = self.start()
        run.turn()
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("verifying",))
        run.settle_verification()
        self.assertEqual(self.job.call_count, 2)
        proposal.assert_called_once()
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("probe passed",))
        self.assertFalse(self.db.execute("select 1 from engineering where status='verifying'").fetchone())

    @patch.object(workers, "proposal")
    def test_requesting_job_recovers_without_duplicate_inflight_outcome(self, proposal):
        proposal.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.start().turn()
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("requesting",))
        run = self.start()
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("pending",))
        with patch.object(workers, "discover_routes"):
            workers.setup(self.db, None)
        self.assertEqual(self.db.execute("select distinct outcome from calls").fetchall(),
                         [("interrupted",)])

    @patch.dict("os.environ", {"EB_SIMPLIFY": "1"})
    def test_dispatch_interleaves_engineering_and_scalar_work(self):
        self.db.execute("create table routines(game text,address integer,status text,size integer)")
        self.db.execute("insert into routines values('ebbr',1,'verified',1)")
        code = "uint16_t leaf_000001(void) { return 0; }"
        unit = (SimpleNamespace(start=1, callees=()), code, ())
        plans = {"ebbr": ({"leaf_000001": unit}, [])}
        self.db.execute("insert into simplified values(?,?)", (sha256(code.encode()).hexdigest(), code))
        events = []
        engineering = Mock()

        def turn():
            events.append("engineering")
            return (True, 0) if events.count("engineering") == 1 else (False, 0)

        engineering.turn.side_effect = turn

        @contextmanager
        def worktree(_parent):
            with TemporaryDirectory() as folder:
                yield Path(folder)

        def bounded(*_args):
            events.append("scalar")
            return "verified", (1, "digest")

        git = Mock(return_value="a" * 40)
        publish = Mock(return_value="local")
        with patch.object(workers, "clean", side_effect=lambda _unit, body: body), \
                patch.object(workers, "discover_routes"):
            workers.dispatch(self.db, "refs/heads/x", {"ebbr": b"x"}, plans, worktree, bounded,
                             None, publish, git, Mock(), engineering)
        self.assertEqual(events, ["engineering", "scalar", "engineering"])
        self.assertEqual(self.db.execute("select status from jobs").fetchone(), ("verified",))

    def test_accepted_proposal_does_not_rebuild_inventory(self):
        self.db.execute("create table routines(game text,address integer,status text,size integer)")
        engineering = Mock(accepted=True)
        turns = [(True, 0), (False, 0)]
        engineering.turn.side_effect = lambda: turns.pop(0)
        refresh = Mock()
        workers.dispatch(self.db, "refs/heads/x", {}, {}, lambda _: None, None,
                         None, None, None, Mock(), engineering, refresh)
        refresh.assert_not_called()

    @patch.object(queue, "publish")
    @patch.object(workers, "proposal")
    def test_second_title_mismatch_or_infrastructure_failure_never_publishes(self, proposal, publish):
        proposal.return_value = "answer", self.answer
        self.job.side_effect = [("verified", (True, (10, "digest", [], "negative mismatch"))),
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

    @patch.object(queue, "publish", return_value="local")
    @patch.object(workers, "proposal")
    def test_negative_control_failure_never_publishes(self, proposal, publish):
        proposal.return_value = "answer", self.answer
        self.job.return_value = ("verified", (True, (15, "digest", [], "negative control mismatch")))
        run = self.start()
        run.turn()
        # normal case passes through to publish
        run.turn()
        publish.assert_called_once()

        # reset for a failing negative-control path: verify_with_controls returns False
        self.db.execute("delete from engineering")
        self.db.execute("delete from recipes")
        publish.reset_mock()
        self.job.return_value = ("verified", (False, "negative control unexpectedly passed: case=0"))
        run = self.start()
        run.turn()
        run.turn()
        publish.assert_not_called()
        status, diagnostic = self.db.execute("select status,diagnostic from engineering").fetchone()
        self.assertEqual(status, "pending")
        self.assertIn("negative control", diagnostic)

    @patch.object(queue, "publish", return_value="local")
    @patch.object(workers, "proposal")
    def test_verification_uses_existing_comparison_with_answer(self, proposal, publish):
        proposal.return_value = "answer", self.answer
        run = self.start()
        run.turn()
        run.turn()
        args = self.job.call_args.args
        self.assertEqual(args[0], 120)
        self.assertIs(args[1], rules.verify_with_controls)
        self.assertEqual(args[-1], self.answer)
        publish.assert_called_once()

    @patch.object(workers, "proposal", return_value=("limit", 300))
    def test_quota_is_not_a_failed_attempt(self, proposal):
        run = self.start()
        run.turn()
        run.turn()
        self.assertEqual(proposal.call_args.args[1], workers.CODEX[0])
        self.assertGreater(run.turn()[1], 0)
        self.assertEqual(self.db.execute("select distinct outcome from calls").fetchall(), [("limit",)])
        self.assertEqual(self.db.execute("select status from engineering").fetchone(), ("pending",))
