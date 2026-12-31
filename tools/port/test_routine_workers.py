"""Offline routing checks. Never call a provider or access stored secrets."""
import json
import sqlite3
from unittest import TestCase
from unittest.mock import patch

from tools.port import routine_workers as workers


class Routing(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
          create table models(model text primary key, until real default 0, disabled text default '');
          create table calls(model text, game text, address integer, started real, outcome text);
        """)
        self.db.executemany("insert into models(model) values(?)",
                            [(m,) for m in workers.FREE+workers.GPT])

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

    @patch.object(workers.time, "time", return_value=1000000)
    def test_shared_quota_does_not_stop_free_jobs(self, clock):
        for m in workers.FREE[:2]:
            self.record(m, "refused")
        state, seconds = workers.classify('{"type":"error","error":{"status":429,"retryAfterMs":30000}}')
        self.assertEqual((state, seconds), ("limit", 30))
        workers.cooldown(self.db, workers.GPT[0], state, seconds)
        self.assertEqual(self.choose(), (None, 1000030))
        self.assertIn(self.choose(2)[0], workers.FREE)
        self.assertEqual(self.choose(now=1000030), (workers.GPT[0], 0))

    @patch.dict("os.environ", {"EB_LUNA_18000": "2", "EB_LUNA_604800": "3"})
    def test_rolling_caps(self):
        luna = workers.GPT[0]
        self.record(luna, "verified", 990000)
        self.record(luna, "interrupted", 999999)
        self.assertEqual(workers.budget(self.db, luna, 1000000), 1008000)
        self.assertEqual(workers.budget(self.db, luna, 1008000), 0)
        self.record(luna, "limit", 1008000)
        self.assertEqual(workers.budget(self.db, luna, 1008000), 1594800)
