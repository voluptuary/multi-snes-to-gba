import json
from contextlib import ExitStack, nullcontext
from pathlib import Path
import subprocess
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.port import automation as lanes


class LaneTest(unittest.TestCase):
    def test_verification_releases_only_the_model_and_keeps_the_card_claimed(self):
        (self.root/"task-cards.jsonl").write_text("\n".join(map(json.dumps, self.cards)))
        busy = set()
        models = lanes.workers.FREE
        item, route, _ = lanes.next_job(self.db, "free", models, busy, 1)
        for other in set(models)-busy:
            lanes.pause(self.db, other, 100, "timeout")

        def integrate(base, key, answer, before, log):
            self.assertEqual(log.name, "free-"+route[0].split("/")[-1]+"-3.log")
            self.assertEqual(self.db.execute("select state from cards where id='3'").fetchone(), ("running",))
            next_item, next_route, _ = lanes.next_job(self.db, "free", models, busy, 2)
            self.assertEqual(next_route, route)
            self.assertEqual(next_item[0]["blocker"], "2")
            return "rev"

        with ExitStack() as reservation, patch.object(lanes, "git", return_value="base"), \
                patch.object(lanes, "verified", return_value={1}), \
                patch.object(lanes, "request", return_value=("answer", '{"a":"a"}')), \
                patch.object(lanes, "integrate", side_effect=integrate):
            reservation.callback(lanes.release_model, busy, route[0])
            lanes.attempt(self.db, "free", item, None, route, reservation)
        self.assertEqual(busy, set(route))
        self.assertEqual(self.db.execute("select state from cards where id='3'").fetchone(), ("merged",))

    def test_free_jobs_reserve_distinct_models_and_cards_until_release(self):
        (self.root/"task-cards.jsonl").write_text("\n".join(map(json.dumps, self.cards)))
        busy = set()
        models = lanes.workers.FREE
        lanes.pause(self.db, models[1], 20, "transport")
        jobs = [lanes.next_job(self.db, "free", models, busy, 10) for _ in range(3)]
        self.assertEqual(busy, {models[0], models[2]})
        self.assertEqual([job[0][0]["blocker"] for job in jobs[:2]], ["3", "2"])
        self.assertIsNone(jobs[2][0])
        self.assertEqual(self.db.execute("select count(*) from cards").fetchone(), (2,))
        item, route, _ = lanes.next_job(self.db, "free", models, busy, 20)
        self.assertEqual(route, (models[1],))
        self.assertEqual(item[0]["blocker"], "1")
        self.assertEqual(self.db.execute("select count(*) from calls").fetchone(), (0,))

    def test_unavailable_free_routes_leave_unowned_work_for_premium(self):
        (self.root/"task-cards.jsonl").write_text(json.dumps(self.cards[0]))
        models = lanes.workers.FREE
        for model in models:
            lanes.pause(self.db, model, 100, "limit")
        self.assertIsNone(lanes.next_job(self.db, "free", models, set(), 10)[0])
        job, routes, _ = lanes.next_job(self.db, "opencode", lanes.workers.GPT, set(), 10)
        self.assertEqual(job[0]["blocker"], "1")
        self.assertEqual(routes, lanes.workers.GPT)

    def test_transport_failure_is_recorded_without_leaking_or_pausing_other_models(self):
        item = lanes.claim(self.db, "free", self.cards, 0)
        with patch.object(lanes, "git"), patch.object(lanes, "verified"), \
                patch.object(lanes, "request", side_effect=lanes.workers.TemporaryFailure("secret", 8)), \
                patch("builtins.print") as output:
            lanes.attempt(self.db, "free", item, None, lanes.workers.FREE)
        self.assertNotIn("secret", str(output.call_args_list))
        self.assertIn("transport exit=8", str(output.call_args_list))
        model, outcome = self.db.execute("select model,outcome from calls").fetchone()
        self.assertEqual(outcome, "transport")
        self.assertEqual(self.db.execute("select lane from accounts").fetchall(), [(model,)])
        self.assertEqual(self.db.execute("select state,failures from cards").fetchone(), ("ready",0))
        with patch.object(lanes, "request", side_effect=OSError), self.assertRaises(OSError):
            lanes.call(self.db, "free", model, "prompt", None)
        self.assertEqual(self.db.execute("select count(*) from calls where outcome='running'").fetchone(),(0,))

    def test_only_new_candidate_mismatch_is_a_functional_failure(self):
        folder = self.root/"build/routine-batch"
        folder.mkdir(parents=True)
        for code, key in ((3,"new"),(3,"old"),(2,"new")):
            (folder/"candidate-error.json").write_text(json.dumps([key, "source mismatch"]))
            failure = subprocess.CalledProcessError(code, "replay")
            with patch.object(lanes.subprocess, "run", side_effect=[None,None,None,failure]) as run, \
                    self.assertRaises(ValueError if (code,key)==(3,"new") else subprocess.CalledProcessError):
                lanes.gates(self.root, self.root/"test.log", candidate="new")
            self.assertEqual(run.call_args.args[0][-3:],["--replay","--candidate","new"])

    @patch.dict("os.environ", EB_ICEMAN_WEIGHT="4")
    def test_free_weighted_share_and_independent_provider_limits(self):
        models = lanes.workers.FREE
        now = 100000
        def route(n, outputs, ready=models):
            return lanes.free_route(self.db, ready, now, dict(prompt="$C00000 op\n"*n, outputs=range(outputs)))
        self.assertEqual(route(12, 7), models[2])
        self.assertEqual(route(13, 7), models[1])
        self.assertEqual(route(6, 8), models[1])
        self.assertEqual(route(20, 7), models[0])
        self.assertEqual(route(5, 10), models[0])
        self.assertEqual(route(20, 7, models[1:]), models[1])
        self.assertEqual(route(20, 7, models[2:]), models[2])
        for _ in range(12):
            model = route(6, 4)
            self.db.execute("insert into calls values(?,'free',0,?,'answer')", (model, now))
        self.assertEqual(dict(self.db.execute("select model,count(*) from calls group by model")),
                         dict(zip(models, (2,2,8))))
        self.db.commit()
        with patch.object(lanes.time, "time", return_value=now), patch.object(lanes, "git"), \
                patch.object(lanes, "verified"), patch.object(lanes, "request",
                    return_value=("limit", 600)) as request:
            for i in range(3):
                item = lanes.claim(self.db, "free", self.cards, now)
                lanes.attempt(self.db, "free", item, None, models)
                self.assertEqual(request.call_count, i+1)
                self.assertIsNone(self.db.execute("select due from accounts where lane='free'").fetchone())
        self.assertEqual([call.args[1] for call in request.call_args_list], [models[2], *models[:2]])
        self.assertEqual(dict(self.db.execute("select lane,due from accounts")),
                         dict.fromkeys(models, now+600))

    def test_confirm_only_one_import_not_provider_limits_or_call_history(self):
        now = 100000
        with sqlite3.connect(self.root/"manifest.sqlite") as old:
            old.executescript("create table calls(model,started,outcome);create table models(model,until);")
            old.execute("insert into models values(?,?)", (lanes.workers.GPT[1], now+9000))
            old.execute("insert into calls values(?,?,'limit')", (lanes.workers.GPT[1], now-70))
        with patch.object(lanes.time, "time", return_value=now), \
                patch.object(lanes, "git", return_value=str(self.root/".git")):
            lanes.migrate(self.db)
            lanes.confirm_opencode_reset()
            lanes.migrate(self.db)
            self.assertEqual(lanes.budget(self.db,"opencode",lanes.workers.GPT[2],None),0)
            lanes.pause(self.db, "opencode", now+9000, "limit")
            lanes.migrate(self.db)
            with self.assertRaisesRegex(RuntimeError, "no active imported"):
                lanes.confirm_opencode_reset()
            for model in lanes.workers.GPT:
                self.assertEqual(lanes.budget(self.db,"opencode",model,None),now+9000)
        self.assertEqual(self.db.execute("select count(*) from calls").fetchone(),(1,))

    def test_publish_only_verified_additions_without_private_history(self):
        remote = self.root / "remote.git"
        work = self.root / "repo"
        work.mkdir()
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=work, text=True).strip()

        git("init", "-q", "-b", "main")
        git("init", "-q", "--bare", str(remote))
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.invalid")
        git("config", "commit.gpgSign", "false")
        git("remote", "add", "origin", str(remote))
        path = work / lanes.RECIPES
        path.parent.mkdir()
        path.write_text("{}\n")
        git("add", lanes.RECIPES)
        git("commit", "-qm", "baseline")
        base = git("rev-parse", "HEAD")
        git("push", "-q", "origin", "main")
        git("switch", "-qc", lanes.BRANCH)
        (work/"private").touch()
        git("add", "private")
        git("commit", "-qm", "not for publication")
        with patch.object(lanes, "git", side_effect=git), patch.object(lanes, "ROOT", work):
            lanes.publish_recipes()  # disabled on a fresh clone
            git("config", "earthbound.publishRecipes", "true")
            with self.assertRaisesRegex(ValueError, "synchronize"):
                lanes.publish_recipes()
            git("rm", "-q", "private")
            recipe = {"a":"a"}
            path.write_text(json.dumps({"k":recipe}, indent=2)+"\n")
            git("commit", "-qam", "candidate")
            folder = work/"build/routine-batch"
            folder.mkdir(parents=True)
            with patch.object(lanes, "OUT", folder), sqlite3.connect(folder/"replay.sqlite") as db:
                db.executescript("""
                    create table routines(game,address,status,cases);
                    insert into routines values('ebbr',1,'verified',2);
                    create table engineering(id,games,address,status,evidence);
                    create table recipes(id,answer);
                    insert into engineering values('k','ebbr',1,'probe passed',
                        '{"ebbr":{"negative_control":true,"cases":2}}');
                """)
                with self.assertRaisesRegex(ValueError, "differs from replay"):
                    lanes.publish_recipes()
                self.assertEqual(git("rev-parse", "origin/main"), base)
                db.execute("insert into recipes values('k',?)", (json.dumps(recipe),))
                db.commit()
                lanes.publish_recipes()
                self.assertEqual(git("rev-parse", "origin/main^"), base)
                self.assertEqual(git("diff", "--name-only", "origin/main", "HEAD"), "")
                self.assertEqual(git("log", "--format=%s", "origin/main", "--", "private"), "")
                lanes.publish_recipes()
                self.assertEqual(git("rev-parse", "origin/main^"), base)

    def test_fork_baselines_are_complete_without_local_state(self):
        cards = list(lanes.baseline_cards())
        pairs = [(game, int(pc[1:],16)) for line in cards
                 for game, pc, _ in json.loads(line)["entries"]]
        self.assertEqual(len(pairs), 367)
        self.assertEqual(len(set(pairs)), len(pairs))
        self.assertEqual(lanes.cohort_progress(cards, set()), (235,0))
        self.assertEqual(lanes.cohort_progress(cards, set(pairs)), (235,235))
        floor = {"isolated": set(), "linked": set()}
        for line in (lanes.ROOT/"port/coverage-floor.txt").read_text().splitlines():
            scope, game, *entries = line.split()
            floor[scope].update((game, int(pc,16)) for pc in entries)
        self.assertEqual(len(floor["isolated"]), 471)
        self.assertEqual(len(floor["linked"]), 38)
        self.assertEqual(lanes.cohort_progress(cards, floor["isolated"]), (235,92))

    def test_setup_never_touches_deployed_queue(self):
        with patch.object(lanes, "git", return_value=""), patch.object(lanes.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "existing automation"):
                lanes.setup()
            run.assert_not_called()

    def test_plan_hidden_prerequisites_before_visible_caller(self):
        def local(addr, *needs):
            return dict(local={"composition":"x"}, pairs=[("ebbr",addr)], requires=needs)
        known = {"3":local(3,("ebbr",2),("ebgsb",2)),
                 "hidden":local(2,("ebbr",1)), "1":local(1),
                 "cycle":local(4,("ebbr",4)), "other":local(5,("ebgsb",1))}
        before = {("ebgsb",2)}
        self.assertEqual(list(lanes.local_claims(self.db,self.cards,known,before)), ["1","hidden","3"])
        self.assertEqual(before, {("ebgsb",2)})
        self.assertEqual(self.db.execute("select count(*) from cards").fetchone(),(3,))

    def test_unavailable_helper_is_not_a_planned_gain(self):
        known = {"3":dict(local={"a":"1"}, requires=[["ebbr",1]]),
                 "1":dict(local={"a":"0"}, pairs=[["ebbr",1]])}
        with self.db:
            self.db.execute("insert into cards(id,lane,state) values ('1','free','running')")
        self.assertEqual(list(lanes.local_claims(self.db,self.cards,known,set())),[])
        self.assertEqual(self.db.execute("select id,lane,state from cards").fetchall(),
                         [("1","free","running")])

    def test_cohort_requires_every_title_even_when_blocker_key_disappears(self):
        row = dict(cause="nested calls", blocker="call", entries=[
            ["ebbr", "$C11111", "nested calls"], ["ebgsb", "$C11111", "nested calls"]])
        lines = [json.dumps(row)]
        passed = {("ebbr",0xc11111), ("ebgsb",0xc22222)}
        self.assertEqual(lanes.cohort_progress(lines, passed), (1,0))
        passed.add(("ebgsb",0xc11111))
        self.assertEqual(lanes.cohort_progress(lines, passed), (1,1))
        for invalid in ([], lines*2, [json.dumps(dict(row, entries=[]))]):
            with self.assertRaises(ValueError):
                lanes.cohort_progress(invalid, passed)

    def test_new_local_contract_reclaims_only_inactive_model_work(self):
        known = {str(n): dict(local={"composition": "digest"}) for n in range(1, 4)}
        with self.db:
            self.db.executemany("insert into cards(id,lane,state,failures,due) values(?,?,?,?,?)",
                                [("3", "opencode", "ready", 1, 500),
                                 ("2", "free", "parked", 3, 0),
                                 ("1", "codex", "running", 0, 0)])
            self.db.execute("insert into accounts values ('opencode',500,'hold')")
        for key, failures in (("3", 1), ("2", 3)):
            card, count, _ = lanes.claim(self.db, "local", self.cards, 0, known)
            self.assertEqual((card["blocker"], count), (key, failures))
            lanes.finish(self.db, key, "verified", revision="rev")
        self.assertIsNone(lanes.claim(self.db, "local", self.cards, 0, known))
        self.assertEqual(self.db.execute("select due from accounts").fetchone(), (500,))

    def test_local_batch_keeps_distinct_layouts_and_follows_new_dependencies(self):
        pending = {"3": dict(id="packed", local={"a": "1"}, variants={"word": {"a": "2"}}),
                   "1": dict(id="parent", local={"a": "3"})}
        cards = self.root/"task-cards.jsonl"
        cards.write_text(json.dumps(self.cards[2]))
        batches = []
        def gate(*args, local_batch):
            batches.append(local_batch)
            cards.write_text(json.dumps(self.cards[0]))
            return "revision"
        with patch.object(lanes, "git"), patch.object(lanes, "verified"), \
                patch.object(lanes, "integrate", side_effect=gate):
            lanes.local_pass(self.db, pending)
        self.assertEqual(batches, [{"packed": {"a": "1"}, "word": {"a": "2"}}, {"parent": {"a": "3"}}])
        self.assertFalse(pending)

    def test_local_batch_cannot_hide_a_missing_title_or_recipe(self):
        directory = self.root/"build/routine-batch"
        directory.mkdir(parents=True)
        with sqlite3.connect(directory/"replay.sqlite") as db:
            db.execute("create table engineering(id, games, address, evidence, status)")
            db.execute("""insert into engineering values
                       ('k','one,two',1,'{"one":{},"two":{}}','probe passed')""")
        gains = {("one", 1), ("two", 1)}
        lanes.check_local_gains(self.root, ["k"], gains)
        with self.assertRaisesRegex(ValueError, "coverage gain"):
            lanes.check_local_gains(self.root, ["k"], {("one", 1)})
        with self.assertRaisesRegex(ValueError, "comparison"):
            lanes.check_local_gains(self.root, ["k", "absent"], gains)

    def test_gap_audit_ranks_missing_only_without_dispatch(self):
        (self.root/"task-cards.jsonl").write_text("\n".join(map(json.dumps, self.cards)))
        def inventory(gaps):
            gaps["3"].append(("ebbr", "$123456", "nested calls"))
            return {"2": {"local": {"a": "a"}}}
        with patch.object(lanes, "pending_contracts", side_effect=inventory), \
                patch.object(lanes, "request") as request:
            self.assertEqual(set(lanes.audit_contracts(publish=True)), {"2"})
            request.assert_not_called()
        rows = list(map(json.loads, (self.root/"contract-gaps.jsonl").read_text().splitlines()))
        self.assertEqual([row["blocker"] for row in rows], ["3", "1"])
        self.assertEqual(rows[0]["cause"], "nested calls")
        self.assertEqual(self.db.execute("select count(*) from cards").fetchone(), (0,))

    def test_mixed_gap_survives_a_known_sibling_and_complete_cohort(self):
        (self.root/"task-cards.jsonl").write_text(json.dumps(self.cards[2]))
        (self.root/"nested-cohort.jsonl").write_text("\n".join(
            json.dumps(dict(blocker=str(i), cause="nested calls",
                            entries=[["ebbr", f"${0xc00000+i:06X}", "nested calls"]]))
            for i in range(235)))
        def inventory(gaps):
            gaps["3"].extend([("ebbr", "$C12345", "nested calls"),
                              ("ebgsb", "$C12345", "ambiguous or missing caller")])
            return {"3": {"local": {"a": "a"}}}
        with patch.object(lanes, "pending_contracts", side_effect=inventory), \
                patch.object(lanes, "verified", return_value={("ebbr",0xc00000+i) for i in range(235)}), \
                patch("builtins.print") as report:
            lanes.audit_contracts(publish=True)
            report.assert_any_call("Dynamic nested-call gaps: 1 including 1 mixed")
            report.assert_any_call("Nested-call target:", "open")
        self.assertEqual(len(json.loads((self.root/"contract-gaps.jsonl").read_text())["entries"]), 2)

    def test_free_answers_use_same_integration_and_escalate_only_on_failure(self):
        item = lanes.claim(self.db, "free", self.cards, 0)
        with patch.object(lanes, "git", return_value="base"), patch.object(lanes, "verified",
                return_value={1}), patch.object(lanes, "request", return_value=("answer", '{"a":"a"}')), \
                patch.object(lanes, "integrate", return_value="rev") as gate:
            lanes.attempt(self.db, "free", item, None, lanes.workers.FREE)
            gate.assert_called_once_with("base", "3", {"a": "a"}, {1}, self.root/"free.log")
        lanes.claim(self.db, "free", self.cards, 0)
        lanes.finish(self.db, "2", "limit", delay=30)
        self.assertIsNone(lanes.claim(self.db, "codex", [self.cards[1]], 10**12))
        lanes.finish(self.db, "2", "bad output")
        self.assertEqual(lanes.claim(self.db, "opencode", self.cards, 10**12)[1], 1)

    def test_legacy_budget_migration_is_idempotent_and_live_cannot_raise_caps(self):
        import time
        path = self.root/"legacy.sqlite"
        now = time.time()
        model = lanes.workers.CODEX[0]
        with sqlite3.connect(path) as old:
            old.execute("create table calls(model,started,outcome)")
            old.execute("insert into calls values(?,?,'running')", (model, now))
        for _ in range(2):
            lanes.import_history(self.db, path)
        self.assertEqual(self.db.execute("select count(*) from calls").fetchone(), (1,))
        with patch.dict("os.environ", EB_CODEX_LUNA_18000="1"), \
                patch.object(lanes.routine_limits, "live", return_value=0):
            self.assertEqual(lanes.budget(self.db, "codex", model, self.root), now+18000)

    def test_local_contract_never_spends_a_call(self):
        known = {"3": dict(id="x", local={"a":"a"})}
        self.assertIsNone(lanes.claim(self.db, "free", self.cards, 0, known))
        (self.root/"task-cards.jsonl").write_text(json.dumps(self.cards[2]))
        with patch.object(lanes, "git"), patch.object(lanes, "verified"), \
                patch.object(lanes, "integrate", return_value="rev"), patch.object(lanes, "request") as cli:
            lanes.local_pass(self.db, known)
            cli.assert_not_called()
        self.assertEqual(self.db.execute("select revision from cards").fetchone(), ("rev",))

    def test_private_harness_provision(self):
        header = self.root/"build/usr/include/mgba/core/core.h"
        header.parent.mkdir(parents=True)
        header.touch()
        tree = self.root/"private"
        tree.mkdir()
        with patch.object(lanes, "ROOT", self.root):
            lanes.provision(tree)
        self.assertTrue((tree/header.relative_to(self.root)).samefile(header))
        self.assertFalse((tree/"build/test.so").exists())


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

    def test_premium_lanes_skip_unsupported_even_if_higher_ranked(self):
        unsupported = dict(blocker="unknown", routines=1000)
        for lane in ("codex", "opencode"):
            item = lanes.claim(self.db, lane, [unsupported, *self.cards], 0)
            self.assertIn(item[0], self.cards)
            self.assertIsNone(lanes.claim(self.db, lane, [unsupported], 0))
        self.assertEqual(self.db.execute("select count(*) from cards").fetchone(), (2,))
        with patch.object(lanes, "call") as cli, patch.object(lanes, "verified"), patch.object(lanes, "git"):
            (self.root / "contracts.json").write_text("{}")
            lanes.attempt(self.db, "opencode", item, None, lanes.workers.GPT)
            cli.assert_not_called()

    def test_preview_respects_ownership_without_reserving_work(self):
        cards = [dict(blocker="analysis", routines=99), *self.cards]
        (self.root / "task-cards.jsonl").write_text("\n".join(map(json.dumps, cards)))
        lanes.claim(self.db, "opencode", cards, 0)
        lanes.finish(self.db, "3", "retry")
        known = json.loads((self.root / "contracts.json").read_text())
        with patch.object(lanes, "pending_contracts", return_value=known), \
                patch.object(lanes, "request") as cli, patch("builtins.print") as output:
            lanes.dry_run()
            cli.assert_not_called()
            output.assert_any_call("codex", "2")
            output.assert_any_call("opencode", "3")
        self.assertEqual(self.db.execute("select id,state from cards").fetchall(), [("3", "ready")])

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
        with sqlite3.connect(evidence / "replay.sqlite") as replay:
            replay.execute("create table engineering(id,diagnostic)")
            replay.execute("insert into engineering values('k','expected 2, got 0')")
        (evidence / "task-cards.jsonl").write_text("fixture")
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
                    with self.assertRaises((ValueError, subprocess.CalledProcessError)) as failure_info:
                        lanes.integrate("base", "k", {}, before, None)
                    if failure == "equal":
                        self.assertIn("expected 2, got 0", str(failure_info.exception))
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
