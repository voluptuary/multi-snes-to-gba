import io
import json
import sqlite3
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.port import routine_batch


class RecipeUnits(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("create table routines(game text,address integer,size integer,callers text,callees text,hardware text,status text,reason text,cases integer default 0,thumb_sha256 text default '',timeouts integer default 0,primary key(game,address))")
        self.db.execute("create table engineering(id text primary key,lane text,address integer,games text,priority integer,status text,model text,answer text,diagnostic text,cases integer,evidence text,revision text,reservation integer)")
        self.db.execute("create table recipes(id text primary key,answer text)")

    def tearDown(self):
        self.db.close()

    def test_load_recipe_units_reads_accepted_recipes(self):
        # accepted recipe for C01A86 (both games)
        answer = json.dumps({"a": "a|255", "x": "896", "y": "y", "p": "(p&64)|3", "fill": "255"})
        self.db.execute("insert into recipes values('k1',?)", (answer,))
        self.db.execute("insert into engineering values('k1','compiler',?, 'ebbr,ebgsb',0,'probe passed','recipe-cache',?,'',256,'{}','',null)",
                        (0xC01A86, answer))
        # a fake rule/candidate
        rule = type("R", (), {"start": 0xC01A86, "render": lambda self, a: "/*code*/", "negative": lambda self, a: "/*neg*/"})()
        with patch.object(routine_batch.engineering_rules, "discover", return_value=[rule]), \
             patch.object(routine_batch, "analyze", return_value=object()), \
             patch.object(routine_batch, "discover", return_value=({}, {})), \
             patch.object(routine_batch, "inventory", return_value=[]):
            units = routine_batch.load_recipe_units(self.db, "ebbr", b"image", {})
        self.assertIn("rule_c01a86", units)
        got_rule, code, got_answer = units["rule_c01a86"]
        self.assertIs(got_rule, rule)
        self.assertEqual(code, "/*code*/")
        self.assertEqual(got_answer, answer)

    def test_load_recipe_units_ignores_other_game(self):
        answer = json.dumps({"a": "a|255", "x": "896", "y": "y", "p": "(p&64)|3", "fill": "255"})
        self.db.execute("insert into recipes values('k1',?)", (answer,))
        self.db.execute("insert into engineering values('k1','compiler',?, 'ebbr',0,'probe passed','recipe-cache',?,'',256,'{}','',null)",
                        (0xC01A86, answer))
        rule = type("R", (), {"start": 0xC01A86, "render": lambda self, a: "/*code*/"})()
        with patch.object(routine_batch.engineering_rules, "discover", return_value=[rule]), \
             patch.object(routine_batch, "analyze", return_value=object()), \
             patch.object(routine_batch, "discover", return_value=({}, {})), \
             patch.object(routine_batch, "inventory", return_value=[]):
            units = routine_batch.load_recipe_units(self.db, "ebgsb", b"image", {})
        self.assertEqual(units, {})

    def test_probe_dispatches_to_engineering_rule(self):
        rule = routine_batch.engineering_rules.Rule(0xC01A86, "RTL", False, ())
        answer = "{}"
        units = {"rule_c01a86": (rule, "/*code*/", answer)}
        with patch.object(routine_batch.engineering_rules, "verify", return_value=(True, (128, "deadbeef", []))) as verify:
            cases, digest = routine_batch.probe(Path("/tmp"), "ebbr", b"img", units, "rule_c01a86")
        verify.assert_called_once_with(Path("/tmp"), "ebbr", b"img", rule, "/*code*/")
        self.assertEqual((cases, digest), (128, "deadbeef"))

    def test_probe_engineering_rule_broken_uses_negative(self):
        rule = routine_batch.engineering_rules.Rule(0xC01A86, "RTL", False, ())
        units = {"rule_c01a86": (rule, "/*code*/", "{}")}
        with patch.object(routine_batch.engineering_rules.Rule, "negative", return_value="/*neg*/"):
            with patch.object(routine_batch.engineering_rules, "verify", return_value=(False, "mismatch")) as verify:
                with self.assertRaises(routine_batch.ProbeError):
                    routine_batch.probe(Path("/tmp"), "ebbr", b"img", units, "rule_c01a86", broken=True)
        verify.assert_called_once_with(Path("/tmp"), "ebbr", b"img", rule, "/*neg*/")


class ReportStatus(TestCase):
    def test_report_none_does_not_write_status(self):
        with TemporaryDirectory() as tmp:
            status = Path(tmp) / "STATUS.md"
            status.write_text("original\n")
            with patch.object(routine_batch, "STATUS", status):
                routine_batch.report(None, "note", status_path=None)
            self.assertEqual(status.read_text(), "original\n")

    def test_report_custom_path_does_not_touch_default_status(self):
        with TemporaryDirectory() as tmp:
            status = Path(tmp) / "STATUS.md"
            other = Path(tmp) / "inventory-status.md"
            status.write_text("original\n")
            with patch.object(routine_batch, "STATUS", status):
                routine_batch.report(None, "note", status_path=other)
            self.assertEqual(status.read_text(), "original\n")
            self.assertIn("note", other.read_text())


class RankedCoverage(TestCase):
    def test_report_separates_isolated_linked_and_remaining(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            create table metadata(key,value);
            insert into metadata values('source','fixture');
            create table routines(game,address,status,size,callers,callees,hardware,cases,
                                  thumb_sha256,reason);
            insert into routines values
                ('ebbr',1,'verified',1,'[2]','[]','[]',16,'hash','commit'),
                ('ebbr',2,'untested',null,'[]','[1]','[]',0,'','$000002 -> $000001: unresolved callee'),
                ('ebgsb',3,'needs framework',3,'[]','[]','[\"$2100\"]',0,'','unsupported');
        """)
        with TemporaryDirectory() as tmp, patch.object(routine_batch, "OUT", Path(tmp)), \
                patch.object(routine_batch, "linked_verified",
                             return_value={("ebbr", 1), ("ebgsb", 3), ("other", 99)}):
            status = Path(tmp)/"report.md"
            routine_batch.report(db, "test", status_path=status)
            report = status.read_text()
            self.assertIn("1/3 isolated-verified", report)
            self.assertIn("3 entries; 1 explicit linked entries are outside", report)
            self.assertIn("Remaining unverified: 1/3", report)
            self.assertIn("$000002 -> $000001: unresolved callee", report)
            self.assertEqual(len((Path(tmp)/"routines.tsv").read_text().splitlines()), 4)
        db.close()

    def test_blocker_ranking_counts_dependency_chains(self):
        db = sqlite3.connect(":memory:")
        db.executescript("""
            create table routines(game,address,status,reason,callees);
            insert into routines values
                ('ebbr',16,'untested','$000010 -> $000020: unresolved callee','[32]'),
                ('ebbr',32,'untested','$000020: LDA absx: unbound read','[]'),
                ('ebbr',48,'blocked','unverified dependency','[16]'),
                ('ebgsb',64,'needs framework','$000040: unsupported instruction','[]');
        """)
        ranking = routine_batch.blocker_ranking(db, examples=True)
        self.assertEqual(ranking[0]["blocker"], "$000020: LDA absx: unbound read")
        self.assertEqual(ranking[0]["routines"], 3)
        self.assertEqual(ranking[0]["titles"]["ebbr"], 3)
        self.assertIn("examples", ranking[0])
        db.close()


class OfflineCli(TestCase):
    def test_help_exposes_only_offline_modes(self):
        output = io.StringIO()
        with patch.object(sys, "argv", ["routine_batch", "--help"]), redirect_stdout(output):
            with self.assertRaises(SystemExit) as result:
                routine_batch.main()
        self.assertEqual(result.exception.code, 0)
        self.assertIn("--replay", output.getvalue())
        self.assertIn("--engineering", output.getvalue())
        self.assertNotIn("--self-test", output.getvalue())
