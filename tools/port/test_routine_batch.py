import io
import json
import sqlite3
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
