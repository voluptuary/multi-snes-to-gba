import fcntl
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from tools.port import automation, routine_workers as workers


class Automation(unittest.TestCase):
    def test_worker_and_card_lock_only_git_mutations_in_common_directory(self):
        batch = automation.batch
        with TemporaryDirectory() as tmp:
            common = Path(tmp)
            events = []

            def probe(locked):
                with (common / "eb-worktrees.lock").open("a") as handle:
                    if locked:
                        with self.assertRaises(BlockingIOError):
                            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    else:
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

            def git(*args):
                if args == ("rev-parse", "--path-format=absolute", "--git-common-dir"):
                    return str(common)
                probe(True)
                events.append(args[:2])
                if args[1] == "add":
                    Path(args[-2]).mkdir()

            with patch.object(batch, "git", git), patch.object(automation, "git", git), \
                    patch.object(automation, "ROOT", common), patch.object(automation, "private_inputs", list):
                with automation.checkout("HEAD"), batch.worker_worktree("HEAD"):
                    probe(False)
                probe(False)
            self.assertEqual(events, [("worktree","add")]*2+[("worktree","remove")]*2)

    def test_replay_recipes_uses_comparison_only(self):
        from tools.port.engineering_queue import Engineering
        run = Engineering.__new__(Engineering)
        run.db = sqlite3.connect(":memory:")
        run.db.executescript("create table recipes(id,answer); create table engineering(status);")
        run.tasks = {i: (None, []) for i in range(18)}
        run.db.executemany("insert into recipes values(?, 'answer')", [(i,) for i in run.tasks])
        run.verify = Mock()
        run.replay()
        self.assertEqual(run.verify.call_count, 18)

    def test_supervisor_restarts_transient_exit_and_stops_on_gate_failure(self):
        with patch.object(automation.subprocess, "Popen") as cli, \
                patch.object(automation.time, "sleep") as sleep:
            cli.return_value.wait.side_effect = [-9, 0]
            self.assertEqual(automation.supervise(), 0)
            self.assertEqual(cli.call_count, 2)
            sleep.assert_called_once_with(15)
        with patch.object(automation.subprocess, "Popen") as cli, \
                patch.object(automation.time, "sleep") as sleep:
            cli.return_value.wait.return_value = 2
            self.assertEqual(automation.supervise(), 2)
            cli.assert_called_once()
            sleep.assert_not_called()

    def test_supervisor_stops_after_repeated_crashes(self):
        with patch.object(automation.subprocess, "Popen") as cli, \
                patch.object(automation.time, "sleep") as sleep:
            cli.return_value.wait.return_value = -9
            self.assertEqual(automation.supervise(), 1)
            self.assertEqual(cli.call_count, 4)
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [15, 30, 60])

    def test_probe_cache_invalidates_and_ignores_failures(self):
        from tempfile import TemporaryDirectory
        from tools.port import probe_cache
        cli = Mock(return_value=("verified", (10, "ab"*32)))
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for key in ("a", "a", "b", None):
                probe_cache.cached(folder, key, cli)
            self.assertEqual(cli.call_count, 3)
            (folder / "a.json").write_text("bad")
            cli.return_value = "failed", "compiler"
            for _ in range(2):
                self.assertEqual(probe_cache.cached(folder, "a", cli)[0], "failed")
            self.assertEqual(cli.call_count, 5)

    def test_live_reserve_and_provider_error_classification(self):
        from tools.port import routine_limits
        snapshot = {"primary": {"usedPercent": 85, "resetsAt": 123},
                    "secondary": {"usedPercent": 2, "resetsAt": 1000}}
        with patch.dict("os.environ", EB_RESERVE_PERCENT="15"):
            self.assertEqual(routine_limits.due(snapshot, 100), 123)
            self.assertIsNone(routine_limits.due(snapshot, 123))
        output = '\n'.join(['{"type":"item.completed","item":{"type":"error"}}',
                            '{"type":"item.completed","item":{"type":"agent_message","text":"OK"}}',
                            '{"type":"turn.completed"}'])
        self.assertEqual(workers.codex.classify(output), ("answer", "OK"))

    def test_quota_defaults_and_account_caps_are_separate(self):
        db = sqlite3.connect(":memory:")
        db.execute("create table calls(model,game,address,started,outcome)")
        self.addCleanup(db.close)
        for model, caps in ((workers.GPT[0], (50, 500)), (workers.CODEX[0], (50, 500)),
                            (workers.GPT[1], (50, 500)), (workers.GPT[2], (50, 500)),
                            (workers.CODEX[1], (10, 50)), (workers.CODEX[2], (2, 10))):
            self.assertEqual(tuple(cap for _, cap, _ in workers.usage(db, model, 100)), caps)

    @patch.dict("os.environ", {"EB_LUNA_18000": "2", "EB_LUNA_604800": "3"})
    def test_rolling_reservation_expires_without_sharing_provider_lanes(self):
        db = automation.connect(memory=True)
        self.addCleanup(db.close)
        model = workers.GPT[0]
        db.executemany("insert into calls values(?,?,0,?,?)", [
            (model, "opencode", 990000, "verified"),
            (workers.GPT[1], "opencode", 999999, "interrupted"),
            (workers.CODEX[0], "codex", 999999, "verified"),
        ])
        with patch.object(automation.time, "time", return_value=1_000_000):
            for route in workers.GPT:
                self.assertEqual(automation.budget(db, "opencode", route, None), 1_008_000)
            self.assertEqual(automation.budget(db, "codex", workers.CODEX[0], None), 0)
            self.assertEqual(automation.budget(db, "opencode", workers.FREE[0], None), 0)
