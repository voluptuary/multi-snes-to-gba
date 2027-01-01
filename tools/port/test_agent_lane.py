import json
from contextlib import nullcontext
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.port import agent_lane as lanes


class LaneTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        context = patch.object(lanes, "OUT", self.root)
        context.start()
        self.addCleanup(context.stop)
        self.db = lanes.connect()
        self.db.execute("pragma synchronous=OFF")
        self.addCleanup(self.db.close)
        self.cards = [dict(blocker=str(i), routines=i) for i in range(1, 4)]
        (self.root / "contracts.json").write_text(json.dumps({
            str(i): dict(id=str(i), inputs=["a"], outputs=["a"], prompt="derive") for i in range(1, 4)}))

    def test_distinct_claim_crash_cooldown_and_park(self):
        first = lanes.claim(self.db, "codex", self.cards, 0)
        second = lanes.claim(self.db, "opencode", self.cards, 0)
        self.assertEqual([first[0]["routines"], second[0]["routines"]], [3, 2])
        lanes.recover(self.db)
        self.assertEqual(lanes.claim(self.db, "opencode", self.cards, 0)[0], second[0])
        with patch.object(lanes, "git", return_value="base"), patch.object(lanes, "verified"), \
                patch.object(lanes, "checkout", return_value=nullcontext(self.root)), \
                patch.object(lanes, "request", return_value=("limit", 900)):
            lanes.git.side_effect = ["base", ""]
            lanes.attempt(self.db, "codex", first, None, lanes.workers.CODEX)
        self.assertEqual(self.db.execute("select failures,state from cards where id='3'").fetchone(), (0, "ready"))
        self.assertEqual(lanes.claim(self.db, "opencode", self.cards, 10**12)[0]["routines"], 1)
        for i in range(3):
            self.assertEqual(lanes.claim(self.db, "codex", self.cards, 10**12)[1], i)
            lanes.finish(self.db, "3", "failed gate")
        self.assertIsNone(lanes.claim(self.db, "codex", self.cards, 10**12))

    def test_failed_gate_conflict_and_coverage_loss_never_move_branch(self):
        path = self.root / lanes.RECIPES
        path.parent.mkdir()
        evidence = self.root / "build/routine-batch"
        evidence.mkdir(parents=True)
        for name in ("replay.sqlite", "task-cards.jsonl"):
            (evidence / name).write_text("fixture")
        before = {("ebbr", 1)}
        more = before | {("ebgsb", 2)}
        for failure in ("gate", "conflict", "loss", "equal", "pass"):
            path.write_text("{}")
            def git(*args, **kwargs):
                if args[0] == "status":
                    return "M "+lanes.RECIPES
                if args[0] == "cherry-pick" and failure == "conflict":
                    raise subprocess.CalledProcessError(1, args)
                return "hash"

            results = {"gate": [subprocess.CalledProcessError(2, ["make"])],
                       "equal": [before], "loss": [more, more-before]}.get(failure, [more, more])
            with self.subTest(failure=failure), patch.object(lanes, "git", side_effect=git) as cli, \
                    patch.object(lanes, "verified", return_value=before), \
                    patch.object(lanes, "checkout", return_value=nullcontext(self.root)), \
                    patch.object(lanes, "gates", side_effect=results):
                if failure == "pass":
                    self.assertEqual(lanes.integrate("base", "k", {}, before, None), "hash")
                else:
                    with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                        lanes.integrate("base", "k", {}, before, None)
                self.assertEqual(any(c.args[0] == "update-ref" for c in cli.call_args_list), failure == "pass")

    def test_both_fake_routes_reject_gate_edits(self):
        for lane, models in (("codex", lanes.workers.CODEX), ("opencode", lanes.workers.GPT)):
            item = lanes.claim(self.db, lane, self.cards, 0)
            with patch.object(lanes, "git", return_value=""), patch.object(lanes, "verified"), \
                    patch.object(lanes, "checkout", return_value=nullcontext(self.root)), \
                    patch.object(lanes, "request", return_value=("answer", '{"Makefile":"delete tests"}')), \
                    patch.object(lanes, "gates") as cli:
                with self.assertRaises(ValueError):
                    lanes.attempt(self.db, lane, item, None, models)
                cli.assert_not_called()

    def test_cli_processes_limit_crash_and_answer(self):
        import sys
        workers = lanes.workers
        for provider, classify in (("exec", workers.codex.classify), ("run", workers.classify)):
            limit = json.dumps({"type": "error", "error": {"status": 429, "message": "usage limit"}})
            raw = workers.run_cli(self.root, {}, [sys.executable, "-c", f"print({limit!r})", provider], 5)
            self.assertEqual(classify(raw)[0], "limit")
            with self.assertRaises(workers.TemporaryFailure):
                workers.run_cli(self.root, {}, [sys.executable, "-c", "raise SystemExit(9)", provider], 5)
            answer = ('{"type":"item.completed","item":{"type":"agent_message","text":"OK"}}\n'
                      '{"type":"turn.completed"}' if provider == "exec" else
                      '{"type":"text","part":{"text":"OK"}}')
            raw = workers.run_cli(self.root, {}, [sys.executable, "-c", f"print({answer!r})", provider], 5)
            self.assertEqual(classify(raw), ("answer", "OK"))
