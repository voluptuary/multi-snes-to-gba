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
