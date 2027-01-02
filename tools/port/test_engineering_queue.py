"""No account or emulator access. Real source/Thumb controls are part of --preflight."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.port import engineering_queue as queue
from tools.port import engineering_rules as rules


class Expressions(TestCase):
    def test_list_contract_requires_disjoint_slots_and_exact_edges(self):
        code = ((0,"LDX","abs",16), (3,"BMI","rel8",15), (5,"LDA","absx",128),
                (8,"AND","immm",255), (11,"STA","absx",128), (14,"LDA","absx",256),
                (17,"TAX","imp",0), (18,"BPL","rel8",241), (20,"RTL","imp",0))
        rule = rules.recognize(0, code, False)
        self.assertEqual(rule.index, "w0")
        self.assertEqual(rule.words, ((16, False), (128, True), (256, True)))
        rendered = rule.render(json.dumps(rule.local_answer()))
        self.assertLess(rendered.index("w0 > 31u"), rendered.index("out[0]="))
        self.assertIn("w2 < 32768u", rendered)
        self.assertIsNone(rules.recognize(0, code, True))
        for i, value in ((0, 160), (1, 14), (4, 129), (5, 0x1be0), (5, 160), (7, 240)):
            broken = list(code)
            broken[i] = (*code[i][:3], value)
            self.assertIsNone(rules.recognize(0, tuple(broken), False))

    def test_search_contract_handles_miss_and_hit(self):
        code = ((0,"LDY","abs",16), (3,"BMI","rel8",11), (5,"TYX","imp",0),
                (6,"CMP","absx",256), (9,"BEQ","rel8",8), (11,"LDY","absx",128),
                (14,"BPL","rel8",245), (16,"LDA","immm",0), (19,"RTL","imp",0))
        rule = rules.recognize(0, code, False)
        self.assertIn("a==w1", rule.local_answer()["a"])
        self.assertIn("a>=w1", rule.local_answer()["p"])
        self.assertIsNone(rules.recognize(0, code[:4]+((9,"BEQ","rel8",7),)+code[5:], False))

    def test_selector_checks_every_jump_and_byte(self):
        code = ((0,"REP","imm8",49), (2,"AND","immm",255), (5,"BEQ","rel8",17),
                (7,"CMP","immm",1), (10,"BEQ","rel8",18), (12,"CMP","immm",2),
                (15,"BEQ","rel8",19), (17,"CMP","immm",3), (20,"BEQ","rel8",20),
                (22,"BRA","rel8",22), (24,"SEP","imm8",32), (26,"LDA","immm",128),
                (28,"BRA","rel8",16), (30,"SEP","imm8",32), (32,"LDA","immm",0),
                (34,"BRA","rel8",10), (36,"SEP","imm8",32), (38,"LDA","immm",12),
                (40,"BRA","rel8",4), (42,"SEP","imm8",32), (44,"LDA","immm",42),
                (46,"SEP","imm8",32), (48,"RTL","imp",0))
        rule = rules.recognize(0, code, True)
        self.assertTrue(rule.exit_m8)
        rule.negative(json.dumps(rule.local_answer()))
        for i, (_, op, _, value) in enumerate(code):
            if op in ("BRA", "BEQ", "LDA"):
                broken = list(code)
                broken[i] = (*code[i][:3], 256 if op == "LDA" else value+1)
                self.assertIsNone(rules.recognize(0, tuple(broken), True))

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

    def test_control_does_not_consume_or_extend_proposal_limits(self):
        rule = rules.Rule(123, "RTL", False, ())
        # 30 names and 29 additions use 118 AST nodes before corruption.
        expr = "+".join(["a"]*30)
        proposal = dict(a=expr, x="x".ljust(512), y="y", p="p")
        answer = json.dumps(proposal).ljust(8192)
        self.assertIn(rules.expression(expr, rule.inputs), rule.render(answer))
        self.assertEqual(rule.negative(answer).count("^ 65535u"), 4)
        for bad in (answer+" ", json.dumps(dict(proposal, a=expr+"+a")),
                    json.dumps(dict(proposal, x="x".ljust(513)))):
            for render in (rule.render, rule.negative):
                with self.assertRaises(ValueError):
                    render(bad)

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
    def test_signed_probe_never_falls_back_or_moves_ref_on_signer_failure(self):
        from unittest.mock import Mock, call

        git = Mock(side_effect=["true", subprocess.CalledProcessError(1, "git commit-tree")])
        with self.assertRaises(subprocess.CalledProcessError):
            queue.commit_probe(git, "work", "parent", "ref", "tree", "probe")
        self.assertEqual(git.call_args_list, [
            call("config", "--type=bool", "--default=false", "--get", "commit.gpgSign", cwd="work"),
            call("commit-tree", "-S", "tree", "-p", "parent", "-m", "probe", cwd="work"),
        ])

    def test_publish_only_trusted_blobs(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)

            def git(*args, cwd=None, data=None):
                return subprocess.check_output(["git", *args], cwd=cwd or folder,
                                               input=data, text=True).strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            git("config", "commit.gpgSign", "false")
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


class RecipeReplay(TestCase):
    def test_parallel_replay_checks_both_titles_before_serial_publication(self):
        import sqlite3
        from unittest.mock import Mock

        def compare(seconds, operation, folder, game, image, rule, code, answer):
            self.assertEqual(image, game.encode())
            self.assertEqual(code, rule.render(answer))
            self.assertIs(operation, rules.verify_with_controls)
            if game == "ebgsb" and rule.start == failing:
                return "verified", (False, "second title mismatch")
            return "verified", (True, (512, "a"*64, [], "negative rejected"))

        @contextmanager
        def worktree(_parent):
            with TemporaryDirectory() as tmp:
                yield Path(tmp)

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        images = {game: game.encode() for game in ("ebbr", "ebgsb")}
        candidates = {addr: rules.Rule(addr, "RTL", False, ()) for addr in (0xc09907,0xc09909)}
        replay = queue.Engineering(db, "ref", images, {g: candidates for g in images},
                                   worktree, compare, Mock(return_value="parent"), Mock())
        first, second = sorted(replay.tasks)
        failing = replay.tasks[second][0].start
        answer = json.dumps(dict(a="a", x="x", y="y", p="p"))
        db.executemany("insert into recipes values(?,?)", [(second,answer), (first,answer)])
        with patch.object(queue, "publish", return_value="commit") as publish:
            with self.assertRaisesRegex(RuntimeError, "second title mismatch"):
                replay.replay(workers=2)
        publish.assert_called_once()
        self.assertEqual(publish.call_args.args[4], replay.tasks[first][0])
        self.assertEqual(set(publish.call_args.args[-1]), set(images))
        self.assertEqual(db.execute("select id from recipes").fetchall(), [(first,)])

    def test_replay_verifies_each_title_and_publishes_only_after_both_pass(self):
        import sqlite3
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock, patch

        rule = rules.Rule(0xc09907, "RTL", False, (), words=((0x8100, True),), index="x")
        answer = json.dumps(dict(a="a", x="x", y="y", p="p", w0="0"))
        db = sqlite3.connect(":memory:")

        @contextmanager
        def worktree(_parent):
            with TemporaryDirectory() as tmp:
                yield Path(tmp)

        bounded = Mock(side_effect=[
            ("verified", (True, (512, "a"*64, [], "negative rejected"))),
            ("verified", (True, (512, "b"*64, [], "negative rejected"))),
        ])
        with patch.object(queue, "publish", return_value="commit") as publish:
            run = queue.Engineering(db, "ref", {"ebbr": b"one", "ebgsb": b"two"},
                                    {"ebbr": {rule.start: rule}, "ebgsb": {rule.start: rule}},
                                    worktree, bounded, Mock(return_value="parent"), Mock())
            key = next(iter(run.tasks))
            db.execute("insert into recipes values(?,?)", (key, answer))
            run.replay()
        self.assertEqual(bounded.call_count, 2)
        publish.assert_called_once()
        self.assertEqual(db.execute("select status,cases from engineering").fetchone(),
                         ("probe passed", 1024))
        db.close()

    def test_replay_fails_closed_on_title_mismatch(self):
        import sqlite3
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock, patch

        rule = rules.Rule(0xc09907, "RTL", False, (), words=((0x8100, True),), index="x")
        answer = json.dumps(dict(a="a", x="x", y="y", p="p", w0="0"))
        db = sqlite3.connect(":memory:")

        @contextmanager
        def worktree(_parent):
            with TemporaryDirectory() as tmp:
                yield Path(tmp)

        bounded = Mock(side_effect=[
            ("verified", (True, (512, "a"*64, [], "negative rejected"))),
            ("verified", (False, "expected 1, got 0")),
        ])
        with patch.object(queue, "publish") as publish:
            run = queue.Engineering(db, "ref", {"ebbr": b"one", "ebgsb": b"two"},
                                    {"ebbr": {rule.start: rule}, "ebgsb": {rule.start: rule}},
                                    worktree, bounded, Mock(return_value="parent"), Mock())
            key = next(iter(run.tasks))
            db.execute("insert into recipes values(?,?)", (key, answer))
            with self.assertRaisesRegex(RuntimeError, "candidate missing"):
                run.replay(first="missing")
            with self.assertRaisesRegex(queue.RecipeMismatch, "recipe comparison failed") as error:
                run.replay(first=key)
            self.assertEqual(error.exception.key, key)
        publish.assert_not_called()
        self.assertEqual(db.execute("select count(*) from recipes").fetchone(), (0,))
        db.close()
