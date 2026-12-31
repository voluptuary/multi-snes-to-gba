"""Offline routing checks. Never call a provider or access stored secrets."""
import json
import csv
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.port import routine_workers as workers
from tools.port import routine_batch
from tools.port import routine_service


class Routing(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
          create table models(model text primary key, until real default 0, disabled text default '');
          create table calls(model text, game text, address integer, started real, outcome text);
        """)
        self.db.executemany("insert into models(model) values(?)",
                            [(m,) for m in workers.FREE+workers.GPT+workers.CODEX])

    def record(self, model, outcome="failed", when=1000000, address=1):
        self.db.execute("insert into calls values(?,'ebbr',?,?,?)", (model, address, when, outcome))

    def choose(self, address=1, now=1000000):
        return workers.choose(self.db, "ebbr", address, now)

    @patch.object(workers, "launch")
    def test_oauth_only(self, launch):
        for methods in ([], ["key"], ["oauth", "key"], ["oauth", "oauth"], ["oauth"]):
            auth = [{"id": "openai", "connections": [{"method": m} for m in methods]}]
            launch.side_effect = [json.dumps(auth), "openai/gpt-6-luna\n"]
            routes, _ = workers.subscription(None, {})
            self.assertEqual(routes, {workers.GPT[0]} if methods == ["oauth"] else set())
        self.assertNotIn("XDG_DATA_HOME", workers.environment("/tmp"))
        self.assertNotIn("OPENAI_API_KEY", workers.environment("/tmp", plus=True))

    def test_order(self):
        for model in (*workers.FREE[:1], *workers.FREE[:2], *workers.GPT):
            self.assertEqual(self.choose(), (model, 0))
            self.record(model)
        self.assertEqual(self.choose(), (None, 0))

    def test_report_counts_uncompiled_and_framework_entries(self):
        self.db.executescript("""
            create table metadata(key,value);
            create table jobs(game,address,status,diagnostic);
            create table routines(game,address,status,size,callers,callees,hardware,cases,thumb_sha256,reason);
            insert into routines values
                ('test',1,'verified',1,'[2]','[]','[]',16,'hash','commit'),
                ('test',2,'untested',null,'[]','[1]','[]',0,'','indirect call'),
                ('test',3,'needs framework',3,'[]','[]','["$2100"]',0,'','unsupported');
        """)
        with TemporaryDirectory() as tmp, patch.object(routine_batch, "OUT", Path(tmp)), \
                patch.object(routine_batch, "STATUS", Path(tmp)/"report.md"):
            routine_batch.report(self.db, "No eligible work")
            self.assertIn("1/3 verified; 2 outstanding", routine_batch.STATUS.read_text())
            with (Path(tmp)/"routines.tsv").open() as stream:
                rows = {r["entry"]: r for r in csv.DictReader(stream, delimiter="\t")}
            self.assertEqual(len(rows), 3)
            self.assertEqual(rows["$000002"]["callees"], "$000001")
            self.assertEqual(rows["$000003"]["hardware"], "$2100")

    @patch.object(workers.time, "time", return_value=1000000)
    def test_codex_job_never_switches_accounts(self, clock):
        for model in workers.FREE[:2]:
            self.record(model, "refused")
            self.db.execute("insert into calls values(?,'ebgsb',1,1000000,'refused')", (model,))
        self.assertEqual(workers.choose(self.db, "ebgsb", 1, 1000000), (workers.CODEX[0], 0))
        workers.cooldown(self.db, workers.CODEX[0], "limit", 45)
        self.assertEqual(workers.choose(self.db, "ebgsb", 1, 1000000), (None, 1000045))
        self.assertEqual(self.choose(), (workers.GPT[0], 0))

    def test_codex_response(self):
        message = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "body"}})
        self.assertEqual(workers.codex.classify(message+"\n"+'{"type":"turn.completed"}'), ("answer", "body"))
        self.assertNotEqual(workers.codex.classify(message)[0], "answer")
        self.assertEqual(workers.codex.classify(message.replace("agent_message", "command_execution"))[0],
                         "disabled")
        self.assertEqual(workers.codex.classify("usage limit; try again in 42 seconds"), ("limit", 42))

    @patch.object(routine_batch, "report")
    @patch.object(routine_batch.time, "sleep")
    @patch.object(routine_batch, "watch_key", side_effect=["a", "b", "a", "b", "b"])
    @patch.object(routine_batch.os, "execv", side_effect=InterruptedError)
    @patch.object(routine_batch.sqlite3, "connect")
    def test_watch_requires_stable_change(self, connect, execute, key, sleep, report):
        db = Mock()
        with self.assertRaises(InterruptedError):
            routine_batch.watch(db, "a", 0)
        self.assertEqual(key.call_count, 5)
        db.backup.assert_called_once()
        execute.assert_called_once()
        self.assertIn("--continuous", execute.call_args.args[1])

    def test_cli_failure_modes(self):
        with TemporaryDirectory() as folder:
            def run(code, timeout=5):
                return workers.run_cli(folder, {}, [sys.executable, "-c", code], timeout)
            with self.assertRaises(subprocess.TimeoutExpired):
                run("import time; time.sleep(3)", .1)
            with self.assertRaises(workers.TemporaryFailure):
                run("print('x'*2200000)")
            with self.assertRaises(workers.TemporaryFailure):
                run("print('partial answer'); raise SystemExit(1)")
            self.assertEqual(run("print('ok')"), "ok\n")

    def test_malformed_network_results(self):
        for line in ('{"type":"error","error":null}', 'null\n{"type":"text","part":[]}',
                     'network unreachable', 'bad gateway 502', '{"type":"error","error":{"status":503}}'):
            self.assertEqual(workers.classify(line)[0], "transient")
        self.assertEqual(workers.classify('{"type":"error","error":{"status":"429"}}'), ("limit", 900))

    @patch.object(workers.time, "time", return_value=1000000)
    def test_outage_backoff_not_a_failed_attempt(self, clock):
        for i in range(9):
            for model in workers.FREE:
                self.record(model, "transient")
                workers.cooldown(self.db, model, "transient", 30)
            self.assertEqual(self.choose(), (None, 1000000+min(1800, 30*2**i)))
        self.assertIn(self.choose(now=1001800)[0], workers.FREE)

    @patch.object(routine_service.time, "sleep")
    @patch.object(routine_service.subprocess, "Popen")
    def test_refresh_once_then_resume(self, popen, sleep):
        with TemporaryDirectory() as tmp, patch.object(routine_service, "OUT", Path(tmp)):
            (Path(tmp)/"manifest.sqlite").touch()
            popen.return_value.wait.side_effect = [-9, 0]
            self.assertEqual(routine_service.supervise(refresh=True), 0)
            self.assertEqual([call.args[0][4] for call in popen.call_args_list], ["--run", "--resume"])

    @patch.object(routine_service.time, "sleep")
    @patch.object(routine_service.subprocess, "Popen")
    def test_supervisor_stops_on_gate_failure_and_crash_loop(self, popen, sleep):
        popen.return_value.wait.side_effect = [-9, 2]
        self.assertEqual(routine_service.supervise(), 2)
        sleep.assert_called_once_with(15)
        popen.return_value.wait.side_effect = [1]*4
        self.assertEqual(routine_service.supervise(), 1)
        self.assertEqual(sleep.call_count, 4)

    def test_resume_reservations_and_checkpoint(self):
        with TemporaryDirectory() as tmp, patch.object(routine_batch, "OUT", Path(tmp)):
            self.record(workers.GPT[0], "running")
            self.db.commit()
            routine_batch.checkpoint(self.db)
            copy = sqlite3.connect(Path(tmp)/"checkpoint.sqlite")
            self.addCleanup(copy.close)
            with patch.object(workers, "discover_routes"):
                workers.setup(copy, None)
                workers.setup(copy, None)
            self.assertEqual(copy.execute("select outcome from calls").fetchall(), [("interrupted",)])

    @patch.object(workers.time, "time", return_value=1000000)
    def test_shared_quota_does_not_stop_free_jobs(self, clock):
        for m in workers.FREE[:2]:
            self.record(m, "refused")
        state, seconds = workers.classify('{"type":"error","error":{"status":429,"retryAfterMs":30000}}')
        self.assertEqual((state, seconds), ("limit", 30))
        workers.cooldown(self.db, workers.GPT[0], state, seconds)
        self.assertEqual(self.choose(), (workers.CODEX[0], 0))
        self.assertIn(self.choose(2)[0], workers.FREE)
        workers.cooldown(self.db, workers.CODEX[0], "limit", 60)
        self.assertEqual(self.choose(), (None, 1000030))
        self.assertEqual(self.choose(now=1000030), (workers.GPT[0], 0))

    @patch.dict("os.environ", {"EB_LUNA_604800": "1", "EB_CODEX_LUNA_604800": "1"})
    def test_weekly_fallback_shares_codex_budget_between_titles(self):
        for m in workers.FREE[:2]:
            self.record(m, "failed")
        self.record(workers.GPT[0], "verified", 900000, address=2)
        self.assertEqual(self.choose(), (workers.CODEX[0], 0))
        self.db.execute("insert into calls values(?,'ebgsb',3,900001,'verified')", (workers.CODEX[0],))
        self.assertEqual(self.choose(), (workers.GPT[1], 0))
        self.assertEqual(self.choose(now=1504800), (workers.GPT[0], 0))

    def test_fallback_does_not_repeat_failed_tier_or_use_disabled_route(self):
        for m in workers.FREE[:2]:
            self.record(m, "failed")
        self.record(workers.CODEX[0], "refused")
        self.assertEqual(self.choose(), (workers.GPT[1], 0))
        self.db.execute("update models set disabled='no subscription' where model like 'codex/%'")
        self.db.execute("update models set until=1000500 where model like 'openai/%'")
        self.assertEqual(self.choose(), (None, 1000500))

    @patch.dict("os.environ", {"EB_LUNA_18000": "2", "EB_LUNA_604800": "3"})
    def test_rolling_caps(self):
        luna = workers.GPT[0]
        self.record(luna, "verified", 990000)
        self.record(luna, "interrupted", 999999)
        self.assertEqual(workers.budget(self.db, luna, 1000000), 1008000)
        self.assertEqual(workers.budget(self.db, luna, 1008000), 0)
        self.record(luna, "limit", 1008000)
        self.assertEqual(workers.budget(self.db, luna, 1008000), 1594800)
