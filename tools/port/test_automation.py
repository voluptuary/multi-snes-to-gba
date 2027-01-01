from contextlib import nullcontext
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from tools.port import routine_workers as workers


class Automation(unittest.TestCase):
    def test_provider_isolation_and_retry(self):
        db = sqlite3.connect(":memory:")
        with patch.object(workers.codex, "routes", return_value=(workers.CODEX, "")), \
                patch.object(workers, "permissions", side_effect=workers.TemporaryFailure) as fake:
            workers.setup(db, lambda _: nullcontext(Path(".")))
            self.assertEqual(fake.call_count, 4)
            self.assertEqual(db.execute("select count(*) from models where disabled=''").fetchone(), (3,))
            self.assertIn("discovery failed", "\n".join(workers.stats(db)))
            fake.side_effect = None
            with patch.object(workers, "launch", return_value="\n".join(workers.FREE)), \
                    patch.object(workers, "subscription", return_value=(workers.GPT, "")):
                workers.discover_routes(db, lambda _: nullcontext(Path(".")))
            self.assertEqual(db.execute("select count(*) from models where disabled!=''").fetchone(), (0,))

    def test_replay_all_without_dispatch_or_restart_loop(self):
        from tools.port.engineering_queue import Engineering
        from unittest.mock import Mock
        run = Engineering.__new__(Engineering)
        run.db = sqlite3.connect(":memory:")
        run.db.executescript("create table recipes(id,answer); create table engineering(status);")
        run.tasks = {i: (None, []) for i in range(18)}
        run.db.executemany("insert into recipes values(?, 'answer')", [(i,) for i in run.tasks])
        run.verify = Mock()
        run.turn = Mock(side_effect=AssertionError)
        refresh = Mock()
        run.accepted = False
        run.replay()
        self.assertEqual(run.verify.call_count, 18)
        run.refresh_once(refresh)
        refresh.assert_not_called()
        run.accepted = True
        run.refresh_once(refresh)
        run.replay()
        run.refresh_once(refresh)
        refresh.assert_called_once_with(force=True)

    def test_stale_resume_retries_only_once(self):
        from tools.port import routine_service as service
        with patch.object(service.subprocess, "Popen") as cli, patch.object(Path, "exists", return_value=True):
            cli.return_value.wait.side_effect = [78, 78]
            self.assertEqual(service.supervise(), 2)
            self.assertIn("--resume", cli.call_args_list[0].args[0])
            self.assertIn("--run", cli.call_args_list[1].args[0])
            self.assertEqual(cli.call_count, 2)

    def test_probe_cache_invalidates_and_ignores_failures(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock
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
