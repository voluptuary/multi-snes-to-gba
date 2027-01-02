import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time

from tools.port import routine_batch as batch, routine_workers as workers, routine_limits

ROOT, OUT = batch.ROOT, batch.OUT
BRANCH = "auto/integration"
SESSION = "eb-lanes"
LOCK = threading.Lock()
MERGE = threading.Lock()
REPLAY_SLOTS = threading.BoundedSemaphore(2)
RECIPES = "port/recipes.json"
LANES = ("free", "codex", "opencode")


def contracts(gaps=None, accepted=()):
    groups = {}
    blockers = {}
    dependencies = {}
    for game, image in batch.verified_images():
        graph = batch.analyze(image)
        units, summary = batch.discover(image, graph, include_heuristic=False)
        rows = list(batch.inventory(image, graph, units, summary, batch.discover_transfers(image, graph)))
        for addr, _, _, callees, _, _, reason in rows:
            blockers[game, addr] = batch._blocker_key(addr, reason)
            dependencies[game, addr] = json.loads(callees)
        rejected = {}
        for rule in batch.engineering_rules.discover(image, graph, rows, rejected):
            groups.setdefault(rule, []).append(game)
        if gaps is not None:
            for addr, cause in rejected.items():
                gaps[blockers[game, addr]].append((game, f"${addr:06X}", cause))
    result = {}
    for rule, games in groups.items():
        key = sha256(repr((rule, games)).encode()).hexdigest()
        if key in accepted:
            continue
        for blocker in sorted({blockers[g, rule.start] for g in games}):
            local = rule.local_answer()
            contract = result.setdefault(blocker, dict(id=key, inputs=rule.inputs, outputs=rule.outputs,
                                                       prompt="" if local else rule.prompt(""), local=local))
            if local:
                # A single recipe may compare both games, even when only
                # one title's blocker is currently at the top of its chain.
                for game in games:
                    contract.setdefault("pairs", []).append((game,rule.start))
                    contract.setdefault("requires", []).extend(
                        (game,child) for child in dependencies[game,rule.start])
            if contract["id"] != key:
                # The same unresolved call site can require different layouts per title.
                if not local or not contract["local"]:
                    raise RuntimeError("ambiguous model contract: "+blocker)
                contract.setdefault("variants", {})[key] = local
    return result


def connect(memory=False):
    db = sqlite3.connect(":memory:" if memory else OUT / "lanes.sqlite", timeout=30)
    db.executescript("""
        create table if not exists cards(id text primary key, lane text, failures integer default 0,
            state text, reason text, due real default 0, revision text);
        create table if not exists calls(model text, game text, address integer, started real, outcome text);
        create table if not exists accounts(lane text primary key, due real, reason text);
    """)
    return db


def claim(db, lane, cards, now, known=None):
    if known is None:
        known = json.loads((OUT / "contracts.json").read_text())
    with db:
        db.execute("begin immediate")
        for card in sorted(cards, key=lambda c: (-c["routines"], c["blocker"])):
            key = card["blocker"]
            if key not in known:
                continue
            if bool(known[key].get("local")) != (lane == "local"):
                continue
            db.execute("insert or ignore into cards(id,lane,state) values(?,?,'ready')", (key, lane))
            # A new deterministic contract supersedes a model's retry delay
            # or exhausted attempts, not a running claim or a verified merge.
            # Account reservations and call history are independent of cards.
            if lane == "local":
                db.execute("update cards set lane='local',state='ready',due=0 where id=? "
                           "and lane!='local' and state in ('ready','parked')", (key,))
            row = db.execute("update cards set state='running',lane=? where id=? and "
                             "(lane=? or (lane='escalate' and ?!='free')) and state='ready' "
                             "and due<=? returning failures,reason", (lane, key, lane, lane, now)).fetchone()
            if row:
                return card, *row


def finish(db, key, reason, delay=0, revision=None):
    with db:
        db.execute("update cards set failures=failures+?, reason=?, due=?,revision=?,state=case "
                   "when ? is not null then 'merged' when failures+?>=3 then 'parked' else 'ready' end "
                   "where id=?", (int(not delay and not revision), reason[:400], time.time()+delay,
                                  revision, revision, int(not delay and not revision), key))
        if not delay and not revision and reason != "refused":
            db.execute("update cards set lane='escalate' where id=? and lane='free' and state='ready'", (key,))


def status(db, known=None, *, publish=True):
    with LOCK:
        path = ROOT / "STATUS.md"
        head = path.read_text().split("## Account lanes")[0] if path.exists() else "# Native port automation"
        lines = [head.rstrip(), "", "## Account lanes"]
        if known is None and (OUT / "contracts.json").exists():
            known = json.loads((OUT / "contracts.json").read_text())
        if known is not None and (OUT / "task-cards.jsonl").exists():
            cards = (OUT / "task-cards.jsonl").read_text().splitlines()
            supported = sum(json.loads(line)["blocker"] in known for line in cards)
            lines += ["", f"{supported} cards with verification contracts, "
                      f"{len(cards)-supported} analysis-only cards excluded from premium lanes."]
        for lane in ("local", *LANES, "escalate"):
            lines += ["", "### "+lane, ""]
            account = db.execute("select due,reason from accounts where lane=?", (lane,)).fetchone()
            if account and account[0] > time.time():
                lines.append(account[1]+" until "+time.ctime(account[0]))
            for key, state, failures, reason in db.execute(
                    "select id,state,failures,reason from cards where lane=? "
                    "order by (state='running') desc, rowid desc limit 3", (lane,)):
                if state == "ready" and known is not None and key not in known:
                    state = "excluded from premium queue"
                lines.append(f"- {key} | {state} | {failures} failures | {reason or ''}")
        if not publish:
            return "\n".join(lines)
        tmp = path.with_suffix(".lanes.tmp")
        tmp.write_text("\n".join(lines)+"\n")
        tmp.replace(path)


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd,
                                   text=True, stderr=subprocess.PIPE).strip()


def provision(tree):
    """Mirror only the local host harness dependencies, never a prebuilt test.so."""
    usr = ROOT / "build/usr"
    if (usr / "include/mgba/core/core.h").exists():
        (tree / "build").mkdir(exist_ok=True)
        (tree / "build/usr").symlink_to(usr.resolve(), target_is_directory=True)


def check_harness(tree):
    subprocess.run(["make", "build/test.so"], cwd=tree, check=True, timeout=120)
    subprocess.run([sys.executable, "-c", "import ctypes; ctypes.CDLL('./build/test.so')"],
                   cwd=tree, check=True, timeout=30)


def private_inputs():
    """Only the selected inputs, never a user's entire input directory."""
    from tools.port.collection_source import PATCHES, patch_source
    from tools.port.launcher_art import start_path

    yield ROOT / "tools/bin/asar", "tools/bin/asar"
    yield ROOT / "tools/bin/snes9x_libretro.so", "tools/bin/snes9x_libretro.so"
    source = "build/inputs/EarthBound (USA).sfc"
    yield Path(os.getenv("EARTHBOUND", ROOT / source)), source
    selector = "build/inputs/Mother 1+2 (Japan).gba"
    yield ROOT / selector, selector
    patches = patch_source()
    if patches.is_dir():
        for _, name, _ in PATCHES:
            yield patches / (name+".bps"), "build/inputs/"+name+".bps"
    else:
        yield patches, "build/Patches070326.zip"
    image = start_path()
    yield image, image.relative_to(ROOT)


@contextmanager
def checkout(base):
    with TemporaryDirectory(prefix="eb-card-") as tmp:
        tree = Path(tmp) / "tree"
        with batch.worktree_change():
            git("worktree", "add", "--detach", "-q", str(tree), base)
        try:
            provision(tree)
            for src, name in private_inputs():
                dst = tree / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                dst.chmod(dst.stat().st_mode & ~0o222)
            for name in ("build/01 EBBR.sfc", "build/02 EBGSB.sfc", "build/collection",
                         "build/native/menu-cart.bin", "build/native/menu-probe.bin",
                         "build/native/menu-cart.elf", "build/native/menu-probe.elf",
                         "build/native/The EarthBound Collection - File Menu.gba", "build/native/menu-probe.gba"):
                src, dst = ROOT / name, tree / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, dst)
                elif src.exists():
                    shutil.copy2(src, dst)
            cache = ROOT / "build/routine-batch/probe-cache"
            if cache.is_dir():
                shutil.copytree(cache, tree / "build/routine-batch/probe-cache")
            yield tree
        finally:
            with batch.worktree_change():
                git("worktree", "remove", "--force", str(tree))


def verified(folder):
    with sqlite3.connect((folder / "build/routine-batch/replay.sqlite").as_uri()+"?mode=ro",
                         uri=True) as db:
        rows = db.execute("select game,address,cases from routines where status='verified'").fetchall()
        if not rows or any(n <= 0 for _, _, n in rows):
            raise ValueError("missing comparisons")
        if db.execute("select 1 from routines where status in ('failed','running','pending')").fetchone():
            raise ValueError("incomplete sweep")
        for evidence, in db.execute("select evidence from engineering where status='probe passed'"):
            checks = json.loads(evidence)
            if not checks or not all(v["negative_control"] and v["cases"] > 0 for v in checks.values()):
                raise ValueError("missing negative control")
        return {(game, address) for game, address, _ in rows}


def gates(tree, log, collection=False, *, candidate=None):
    env = os.environ.copy()
    for key in ("EARTHBOUND", "TEBC_PATCHES"):
        env.pop(key, None)  # checkout staged the selected inputs under their canonical names
    replay = [sys.executable, "-m", "tools.port.routine_batch", "--replay"]
    if candidate:
        replay.extend(["--candidate", candidate])
    with log.open("ab") as stream:
        for command in (["make"], ["make", "-C", "port", "contracts"], ["git", "diff", "--check", "HEAD"],
                        *([replay] if candidate else []),
                        [sys.executable, "-m", "unittest", "discover", "-s", "tools/port", "-t", "."],
                        *([["make", "collection-check"]] if collection else []),
                        *([] if candidate else [replay])):
            try:
                with REPLAY_SLOTS if command is replay else nullcontext():
                    subprocess.run(command, cwd=tree, env=env, check=True, stdout=stream,
                                   stderr=subprocess.STDOUT, timeout=5400)
            except subprocess.CalledProcessError as exc:
                if command is replay and candidate and exc.returncode == 3:
                    key, error = json.loads((tree / "build/routine-batch/candidate-error.json").read_text())
                    if key == candidate:
                        raise ValueError(error) from exc
                raise
    return verified(tree)


def check_local_gains(tree, keys, gains):
    """A successful sibling must not conceal a missing or blocked local recipe."""
    replay = tree / "build/routine-batch/replay.sqlite"
    with sqlite3.connect(replay.as_uri()+"?mode=ro", uri=True) as db:
        for key in keys:
            row = db.execute("select games,address,evidence from engineering "
                             "where id=? and status='probe passed'", (key,)).fetchone()
            if not row:
                raise ValueError("missing local comparison: "+key)
            games, address, evidence = row
            titles = set(games.split(","))
            if set(json.loads(evidence)) != titles or not all((g, address) in gains for g in titles):
                raise ValueError("missing local coverage gain: "+key)


def integrate(base, key, answer, before, log, *, local_batch=None):
    additions = local_batch if local_batch is not None else {key: answer}
    with checkout(base) as tree:
        path = tree / RECIPES
        recipes = json.loads(path.read_text())
        if recipes.keys() & additions.keys():
            raise ValueError("already integrated")
        recipes.update(additions)
        path.write_text(json.dumps(recipes, indent=2, sort_keys=True)+"\n")
        after = gates(tree, log, candidate=key if local_batch is None else None)
        if local_batch is not None:
            check_local_gains(tree, additions, after-before)
        if not before < after:
            replay = tree / "build/routine-batch/replay.sqlite"
            with sqlite3.connect(replay.as_uri()+"?mode=ro", uri=True) as evidence:
                row = evidence.execute("select diagnostic from engineering where id=?", (key,)).fetchone()
                if row and row[0]:
                    raise ValueError(row[0][:400])
            raise ValueError("coverage did not strictly increase")
        if git("status", "--porcelain", cwd=tree) != "M "+RECIPES:
            raise ValueError("unexpected diff")
        git("add", "--", RECIPES, cwd=tree)
        git("commit", "-m", "Verify bounded recipe "+key if len(additions) == 1
            else f"Verify {len(additions)} local bounded recipes", cwd=tree)
        candidate = git("rev-parse", "HEAD", cwd=tree)
        with MERGE:
            parent = git("rev-parse", BRANCH)
            if "branch refs/heads/"+BRANCH in git("worktree", "list", "--porcelain"):
                raise ValueError("integration checked out")
            with checkout(parent) as merge:
                git("cherry-pick", candidate, cwd=merge)
                merged = gates(merge, log, collection=True)
                current = verified(ROOT)
                if local_batch is not None:
                    check_local_gains(merge, additions, merged-current)
                if not current < merged or not after <= merged:
                    raise ValueError("coverage loss during merge")
                revision = git("rev-parse", "HEAD", cwd=merge)
                for name in ("replay.sqlite", "task-cards.jsonl", "routines.tsv", "STATUS.md"):
                    source = merge / name if name == "STATUS.md" else merge / "build/routine-batch" / name
                    if not source.exists() and name in ("routines.tsv", "STATUS.md"):
                        continue
                    tmp = OUT / (name+".new")
                    shutil.copyfile(source, tmp)
                (OUT / "merging").write_text(revision)
                git("update-ref", "refs/heads/"+BRANCH, revision, parent)
                complete_merge()
                # Publication is independent of the accepted local result. A
                # network failure must not spend another call on the same card.
                try:
                    publish_recipes()
                except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
                    print("Recipe push deferred until next merge or resume:",
                          type(exc).__name__, flush=True)
                return revision


def publish_recipes():
    """Opt-in, fast-forward-only publication of replayed additions, not branch history."""
    if git("config", "--local", "--type=bool", "--default=false", "--get",
           "earthbound.publishRecipes") != "true":
        return
    base = git("rev-parse", "refs/remotes/origin/main")
    tip = git("rev-parse", "refs/heads/"+BRANCH)
    changed = git("diff", "--name-only", "--no-renames", "--ignore-submodules=none", base, tip)
    if not changed:
        return
    if changed != RECIPES or not git("ls-tree", tip, "--", RECIPES).startswith("100644 blob "):
        raise ValueError("synchronize tooling before publishing recipes")
    old = json.loads(git("show", base+":"+RECIPES))
    new = json.loads(git("show", tip+":"+RECIPES))
    added = new.keys() - old.keys()
    if not added or not old.keys() <= new.keys() or any(new[k] != v for k, v in old.items()):
        raise ValueError("not a recipe-only extension")
    # Compare the entire blob (including whitespace) with canonical JSON.
    # No ignored files, working-tree contents or other local commits go out.
    data = json.dumps(new, indent=2, sort_keys=True)+"\n"
    blob = subprocess.check_output(["git", "hash-object", "--stdin"], cwd=ROOT,
                                   input=data, text=True).strip()
    if blob != git("rev-parse", tip+":"+RECIPES):
        raise ValueError("noncanonical recipe file")
    check_local_gains(ROOT, added, verified(ROOT))
    with sqlite3.connect((OUT / "replay.sqlite").as_uri()+"?mode=ro", uri=True) as db:
        answers = dict(db.execute("select id,answer from recipes"))
        if any(k not in answers or new[k] != json.loads(answers[k]) for k in added):
            raise ValueError("recipe differs from replay")
    signing = git("config", "--type=bool", "--default=false", "--get", "commit.gpgSign")
    commit = git("commit-tree", *(["-S"] if signing == "true" else []),
                 git("rev-parse", tip+"^{tree}"), "-p", base,
                 "-m", f"Publish {len(added)} verified native recipe additions")
    subprocess.run(["git", "push", "--no-follow-tags", "--recurse-submodules=no",
                    "origin", commit+":refs/heads/main"], cwd=ROOT, check=True, timeout=120,
                   env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("Published verified recipes on origin/main:", commit, flush=True)


def complete_merge():
    journal = OUT / "merging"
    if journal.exists():
        with LOCK:
            if journal.read_text() == git("rev-parse", BRANCH):
                for name in ("replay.sqlite", "task-cards.jsonl", "routines.tsv", "STATUS.md"):
                    tmp = OUT / (name+".new")
                    if tmp.exists():
                        tmp.replace((ROOT if name == "STATUS.md" else OUT) / name)
            journal.unlink()


def request(lane, model, prompt, home):
    with batch.worker_worktree(BRANCH) as folder:
        return workers.proposal(folder, model, lane+" card", prompt, codex_home=home)


def budget(db, lane, model, home):
    now = time.time()
    row = db.execute("select due from accounts where lane=?", (lane,)).fetchone()
    if row and row[0] > now:
        return row[0]
    if model in workers.FREE:
        return 0
    fallback = 0
    for window, cap, times in workers.usage(db, model, now):
        if cap <= 0:
            return now+900
        # OpenCode ChatGPT is one subscription, not a separate allowance
        # for each model or reasoning variant. Count interrupted calls too.
        if len(times) >= cap:
            fallback = max(fallback, times[-cap]+window)
    if home:
        live = routine_limits.live(workers.codex.CLI, home, now)
        if live is not None:
            # A live window can reset early. Re-read it before dispatching,
            # without shortening rolling caps or a provider's retry-after.
            return max(min(live, now+300), fallback)
    return fallback


def pause(db, lane, due, reason):
    with db:
        db.execute("insert or replace into accounts values(?,?,?)", (lane, due, reason))


def call(db, lane, model, prompt, home):
    start = time.monotonic()
    with db:
        row = db.execute("insert into calls values(?,?,0,?,'running')",
                         (model, lane, time.time())).lastrowid
    state = "interrupted"
    category = ""
    try:
        state, detail = request(lane, model, prompt, home)
    except workers.TemporaryFailure as error:
        state, detail = "transport", 120
        category = str(error)
    finally:
        with db:
            db.execute("update calls set outcome=? where rowid=?", (state, row))
        print(lane, model, state, f"{time.monotonic()-start:.1f}s", category, flush=True)
    return state, detail


def free_route(db, ready, now, contract):
    """Reserve stronger models for longer derivations and wider state changes."""
    deepseek, flint, iceman = workers.FREE
    instructions = sum(line.startswith("$") for line in contract["prompt"].splitlines())
    outputs = len(contract["outputs"])
    if instructions >= 20 or outputs >= 10:
        return next(m for m in (deepseek, flint, iceman) if m in ready)
    if instructions >= 13 or outputs >= 8:
        return next(m for m in (flint, deepseek, iceman) if m in ready)
    weight = int(os.getenv("EB_ICEMAN_WEIGHT", "4"))
    if weight < 1:
        raise ValueError("EB_ICEMAN_WEIGHT must be positive")
    counts = dict(db.execute("select model,count(*) from calls where game='free' and started>? "
                             "group by model", (now-18000,)))
    return min(ready, key=lambda m: (counts.get(m, 0)+1) / (weight if m == iceman else 1))


def release_model(busy, model):
    with LOCK:
        busy.remove(model)


def attempt(db, lane, item, home, models, reservation=None):
    card, failures, diagnostic = item
    blocker = card["blocker"]
    contract = json.loads((OUT / "contracts.json").read_text()).get(blocker)
    if not contract:
        finish(db, blocker, "contract unavailable", delay=900)
        return
    if lane == "free":
        now = time.time()
        cooling = dict(db.execute("select lane,due from accounts where due>?", (now,)))
        ready = [m for m in models if m not in cooling]
        if not ready:
            due = min(cooling[m] for m in models)
            pause(db, lane, due, "free routes unavailable")
            finish(db, blocker, "free routes unavailable", max(1, due-now))
            return
        model = free_route(db, ready, now, contract)
    else:
        model = models[min(failures, len(models)-1)]
    due = budget(db, lane, model, home)
    if due:
        pause(db, lane, due, "reserve or fallback cap")
        finish(db, blocker, "waiting for quota", max(1, due-time.time()))
        return
    print(lane, "dispatching", model, flush=True)
    with LOCK:
        base = git("rev-parse", BRANCH)
        before = verified(ROOT)
    prompt = contract["prompt"]
    if diagnostic:
        prompt += "\nPrevious result: "+diagnostic
    # request() already creates an isolated, restricted worker worktree.
    state, detail = call(db, lane, model, prompt, home)
    if state in ("limit", "timeout", "empty", "transport", "transient", "disabled"):
        delay = float(detail) if state != "disabled" else 900
        route = model if lane == "free" else lane
        pause(db, route, time.time()+delay, state)
        # Retry through another available free model, never a second account.
        finish(db, blocker, state, 1 if lane == "free" else delay)
        return
    if state != "answer":
        finish(db, blocker, state)
        return
    answer = json.loads(detail.strip().removeprefix("```json").removesuffix("```"))
    if not isinstance(answer, dict) or set(answer) != set(contract["outputs"]):
        raise ValueError("invalid output set")
    for expression in answer.values():
        batch.engineering_rules.expression(expression, contract["inputs"])
    log = lane
    if lane == "free" and len(models) == 1:
        log = "free-" + model.split("/")[-1] + "-" + contract["id"][:12]
        if reservation is not None:
            reservation.close()
    with db:
        db.execute("update cards set reason=? where id=? and state='running'",
                   ("verifying in "+log+".log", blocker))
    print(lane, model, "verifying", blocker, "in", log+".log", flush=True)
    revision = integrate(base, contract["id"], answer, before, OUT / (log+".log"))
    finish(db, blocker, "verified", revision=revision)


def next_job(db, lane, models, busy, now):
    row = db.execute("select due from accounts where lane=?", (lane,)).fetchone()
    if row and row[0] > now:
        return None, (), row[0]-now
    if lane == "free":
        cooling = dict(db.execute("select lane,due from accounts where due>?", (now,)))
        ready = [m for m in models if m not in cooling and m not in busy]
        if not ready:
            return None, (), min([cooling[m]-now for m in models if m in cooling]+[10])
    cards = [json.loads(line) for line in (OUT / "task-cards.jsonl").read_text().splitlines()]
    known = json.loads((OUT / "contracts.json").read_text())
    item = claim(db, lane, cards, now, known)
    if lane == "free" and item:
        model = free_route(db, ready, now, known[item[0]["blocker"]])
        busy.add(model)
        models = (model,)
    return item, models, 0


def loop(lane, once, stop, busy):
    db = connect()
    home = workers.codex.HOME if lane == "codex" else None
    models = {"free": workers.FREE, "codex": workers.CODEX, "opencode": workers.GPT}[lane]
    while not stop.is_set():
        with LOCK:
            item, routes, delay = next_job(db, lane, models, busy, time.time())
        if item:
            status(db)
            print(lane, "claimed", item[0]["blocker"], flush=True)
            try:
                with ExitStack() as reservation:
                    if lane == "free":
                        reservation.callback(release_model, busy, routes[0])
                    attempt(db, lane, item, home, routes, reservation)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
                stop.set()
                finish(db, item[0]["blocker"], "infrastructure: "+type(exc).__name__, delay=60)
                raise
            except (ValueError, RuntimeError) as exc:
                reason = type(exc).__name__
                if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
                    reason = str(exc)[:400]
                finish(db, item[0]["blocker"], reason)
            state, reason = db.execute("select state,reason from cards where id=?",
                                       (item[0]["blocker"],)).fetchone()
            print(lane, state, reason, flush=True)
        status(db)
        if once:
            return
        stop.wait(min(60, delay) if delay else 2 if item else 60)


def recover(db):
    with db:
        db.execute("update cards set state='ready',reason='interrupted' where state='running'")
        db.execute("update calls set outcome='interrupted' where outcome='running'")


def import_history(db, path, confirmed=None):
    """Bring forward rolling reservations without opening the old manifest for writing."""
    if not path.is_file():
        return
    with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as old, db:
        if not old.execute("select 1 from sqlite_master where name='calls'").fetchone():
            return
        for model, started, outcome in old.execute(
                "select model,started,outcome from calls where started>?", (time.time()-604800,)):
            lane = "codex" if model in workers.CODEX else "opencode" if model in workers.GPT else "free"
            db.execute("insert into calls select ?,?,0,?,? where not exists "
                       "(select 1 from calls where model=? and started=?)",
                       (model, lane, started, outcome, model, started))
        if old.execute("select 1 from sqlite_master where name='models'").fetchone():
            for model, due in old.execute("select model,until from models where until>?", (time.time(),)):
                lane = "codex" if model in workers.CODEX else "opencode" if model in workers.GPT else model
                if lane == "opencode" and due == confirmed:
                    continue
                db.execute("insert into accounts values(?,?,'prior cooldown') on conflict(lane) "
                           "do update set due=excluded.due,reason=excluded.reason where due<excluded.due",
                           (lane, due))


def pending_contracts(gaps=None):
    accepted = json.loads(git("show", BRANCH+":"+RECIPES))
    return contracts(gaps, accepted)


def cohort_progress(lines, passed):
    """Measure a fixed set, regardless of which parent currently ranks first."""
    cards = {}
    for line in lines:
        row = json.loads(line)
        if row["cause"] != "nested calls":
            continue
        key = row["blocker"]
        if key in cards or not key or not row["entries"]:
            raise ValueError("duplicate or empty nested-call card")
        cards[key] = set()
        for game, pc, cause in row["entries"]:
            if (game not in ("ebbr","ebgsb") or cause != "nested calls" or len(pc) != 7
                    or not pc.startswith("$") or not 0xc00000 <= int(pc[1:],16) <= 0xffffff):
                raise ValueError("invalid nested-call cohort entry")
            cards[key].add((game, int(pc[1:],16)))
    if not cards:
        raise ValueError("empty nested-call cohort")
    return len(cards), sum(entries <= passed for entries in cards.values())


def baseline_cards():
    """One immutable regression group per line; no imported claims or results."""
    for line in (ROOT / "port/nested-calls.txt").read_text().splitlines():
        entries = [[*pair.split(":"), "nested calls"] for pair in line.split()]
        yield json.dumps(dict(blocker=line, cause="nested calls", entries=entries))


def audit_contracts(*, publish=False):
    """Rank missing contracts without creating claims or treating callers as gains."""
    gaps = defaultdict(list)
    known = pending_contracts(gaps)
    cards = [json.loads(line) for line in (OUT / "task-cards.jsonl").read_text().splitlines()]
    missing = []
    counts = Counter()
    for card in sorted(cards, key=lambda c: (-c["routines"], c["blocker"])):
        key = card["blocker"]
        if key in known:
            counts["local" if known[key].get("local") else "model"] += 1
            if not gaps.get(key):
                continue
        entries = sorted(gaps.get(key, ()))
        cause = " + ".join(sorted({row[2] for row in entries})) or "dependency or unmatched entry"
        counts[cause] += 1
        missing.append(dict(blocker=key, affected=card["routines"], cause=cause, entries=entries))
    print(f"{len(cards)} cards: {counts['local']} local, {counts['model']} model, "
          f"{len(missing)} missing contracts", flush=True)
    for cause, count in counts.most_common():
        if cause not in ("local", "model"):
            print(f"{count:4}  {cause}")
    nested = sum(count for cause, count in counts.items() if "nested calls" in cause.split(" + "))
    print(f"Dynamic nested-call gaps: {nested} including {nested-counts['nested calls']} mixed")
    for row in missing[:5]:
        print(f"{row['affected']:4} affected: {row['blocker']} ({row['cause']})")
    cohort = OUT / "nested-cohort.jsonl"
    if cohort.is_file() or (OUT / "replay.sqlite").is_file():
        lines = cohort.read_text().splitlines() if cohort.is_file() else baseline_cards()
        total, done = cohort_progress(lines, verified(OUT.parent.parent))
        print(f"Fixed nested-call cohort: {done}/{total} verified; {total-done} remaining")
        reached = total == done == 235 and nested == 0
        print("Nested-call target:", "reached" if reached else "open")
    if publish:
        tmp = OUT / "contract-gaps.tmp"
        tmp.write_text("".join(json.dumps(row)+"\n" for row in missing))
        tmp.replace(OUT / "contract-gaps.jsonl")
    return known


def confirm_opencode_reset():
    """A user has seen ChatGPT working again. Acknowledge just the old import."""
    with (OUT / "service.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with sqlite3.connect((OUT / "lanes.sqlite").as_uri()+"?mode=ro", uri=True) as db:
            row = db.execute("select due from accounts where lane='opencode' "
                             "and reason='prior cooldown' and due>?", (time.time(),)).fetchone()
        if not row:
            raise RuntimeError("no active imported OpenCode cooldown")
        tmp = OUT / "opencode-reset.tmp"
        tmp.write_text(str(row[0]))
        tmp.replace(OUT / "opencode-reset")
        print("Confirmed early reset for the imported OpenCode hold only. Resume to apply.")


def migrate(db):
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    marker = OUT / "opencode-reset"
    confirmed = float(marker.read_text()) if marker.is_file() else None
    if confirmed is not None:
        with db:
            db.execute("update accounts set due=0, reason='confirmed early reset' "
                       "where lane='opencode' and reason='prior cooldown' and due=?", (confirmed,))
    for folder in {OUT, common / "build/routine-batch"}:
        import_history(db, folder / "manifest.sqlite", confirmed)
        hold = folder / "codex-not-before"
        if hold.exists():
            with db:
                db.execute("insert into accounts values('codex',?,'manual hold') on conflict(lane) "
                           "do update set due=max(due,excluded.due)", (int(hold.read_text()),))


def dry_run(*, preview_history=False):
    db = connect(memory=True)
    path = OUT / "lanes.sqlite"
    if path.exists():
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as source:
            source.backup(db)
    if preview_history:
        migrate(db)
    known = pending_contracts()
    cards = [json.loads(line) for line in (OUT / "task-cards.jsonl").read_text().splitlines()]
    count = sum(card["blocker"] in known for card in cards)
    print(f"{count}/{len(cards)} supported, {len(cards)-count} excluded from premium lanes")
    now = time.time()
    for lane in ("local", "codex", "opencode", "free"):
        if db.execute("select 1 from accounts where lane=? and due>?", (lane, now)).fetchone():
            print(lane, "cooling down")
            continue
        if lane == "local" and any(row.get("pairs") for row in known.values()):
            preview = list(local_claims(db,cards,known,verified(ROOT)))
            print(lane, f"{len(preview)} dependency-ready cards;", preview[0] if preview else "no eligible card")
            continue
        item = claim(db, lane, cards, now, known)
        print(lane, item[0]["blocker"] if item else "no eligible card")


def doctor():
    """No model calls. Exercise the same private checkout used by integration."""
    base = git("rev-parse", BRANCH)
    if git("diff", "--name-only", "HEAD", base, "--", "tools", "Makefile", "port", ":(exclude)port/recipes.json"):
        raise RuntimeError("automation code differs from integration; synchronize before starting")
    with checkout(base) as tree:
        check_harness(tree)
    print("Private mGBA harness built and loaded", flush=True)


def check_baseline():
    isolated = verified(ROOT)
    with sqlite3.connect((OUT / "replay.sqlite").as_uri()+"?mode=ro", uri=True) as db:
        linked = batch.linked_verified(db)
        recipes = {key: json.loads(answer) for key, answer in db.execute("select id,answer from recipes")}
    check_local_gains(ROOT, recipes, isolated)
    expected = json.loads((ROOT / RECIPES).read_text())
    # Three historical expressions predate the current rule identities. They
    # are retained on main, but cannot be counted as replayed comparisons.
    for key in ("624b63f30dce735213244d0362837f006a66d1811b033edbd1fe29f56abad0d9",
                "988a76bdf131faaaa53efa3a28619516f4cf378b5fcfb9f33aeb624485256a80",
                "cca74e0ce686b4540001c58b77be997db1a20e5d72698a5e23224ac877a5fad4"):
        if key not in recipes:
            expected.pop(key, None)
    if expected != recipes:
        raise ValueError("recipe replay differs from checkout")
    for line in (ROOT / "port/coverage-floor.txt").read_text().splitlines():
        scope, game, *entries = line.split()
        actual = {"isolated": isolated, "linked": linked}[scope]
        for pc in entries:
            if (game, int(pc, 16)) not in actual:
                raise ValueError(f"missing {scope} baseline: {game} ${pc}")
    print(f"Reproduced {len(recipes)} active recipes; {len(isolated)} isolated, {len(linked)} linked")


def setup():
    """Build a fork's first queue offline. Never replace an existing deployment."""
    with (OUT / "service.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        head = git("rev-parse", "HEAD")
        if git("status", "--porcelain", "--untracked-files=no"):
            raise RuntimeError("setup requires a clean checkout")
        if git("branch", "--list", BRANCH) or any(
                (OUT / name).exists() for name in ("lanes.sqlite", "merging", "manifest.sqlite")):
            raise RuntimeError("existing automation workspace; use doctor, not setup")
        git("var", "GIT_AUTHOR_IDENT")
        git("var", "GIT_COMMITTER_IDENT")
        for src, name in private_inputs():
            if not str(name).startswith("tools/") and not src.is_file():
                raise FileNotFoundError(src)
        if not (ROOT / "tools/bin/snes9x_libretro.so").is_file():
            subprocess.run(["make", "emu"], cwd=ROOT, check=True)
        subprocess.run(["make", "collection-check"], cwd=ROOT, check=True)
        subprocess.run([sys.executable, "-m", "tools.port.routine_batch", "--replay"],
                       cwd=ROOT, check=True)
        check_baseline()
        if git("rev-parse", "HEAD") != head or git("status", "--porcelain", "--untracked-files=no"):
            raise RuntimeError("checkout changed during setup")
        git("branch", BRANCH, head)
        doctor()
        audit_contracts(publish=True)
        dry_run()


def local_claims(db, cards, pending, before):
    """Stage deterministic prerequisites before their callers, not as evidence.

    A ranking follows only the first unresolved edge. A different diagnostic
    can expose a parent while its required child is hidden below another
    card. Use actual per-title edges, including all variants. Never assume
    an unclaimed, missing, cyclic or model-owned child will pass.
    """
    ranked = {card["blocker"]: card for card in cards}
    candidates = {key: ranked.get(key, dict(blocker=key,routines=0))
                  for key, rule in pending.items()
                  if rule.get("local") and (key in ranked or rule.get("pairs"))}
    planned = set(before)
    while candidates:
        ready = [card for key,card in candidates.items()
                 if all(tuple(dep) in planned for dep in pending[key].get("requires", ()))]
        item = claim(db, "local", ready, time.time(), pending)
        if not item:
            return
        key = item[0]["blocker"]
        del candidates[key]
        planned.update(map(tuple, pending[key].get("pairs", ())))
        yield key


def local_pass(db, pending):
    while True:
        cards = [json.loads(line) for line in (OUT / "task-cards.jsonl").read_text().splitlines()]
        claimed, additions = [], {}
        before = verified(ROOT)
        for key in local_claims(db, cards, pending, before):
            contract = pending[key]
            claimed.append(key)
            additions[contract["id"]] = contract["local"]
            additions.update(contract.get("variants", {}))
            print("local verification:", key, flush=True)
        if not claimed:
            return
        first = next(iter(additions))
        revision = integrate(git("rev-parse", BRANCH), first, additions[first],
                             before, OUT / "local.log", local_batch=additions)
        for key in claimed:
            finish(db, key, "verified", revision=revision)
            del pending[key]


def write_contracts(pending):
    tmp = OUT / "contracts.tmp"
    tmp.write_text(json.dumps(pending))
    tmp.replace(OUT / "contracts.json")


def run(once):
    with (OUT / "service.lock").open("a") as lock, (OUT / "lock").open("a") as batch_lock:
        for handle in (lock, batch_lock):
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        complete_merge()
        if "branch refs/heads/"+BRANCH in git("worktree", "list", "--porcelain"):
            raise RuntimeError("detach the integration checkout before starting lanes")
        doctor()
        verified(ROOT)
        publish_recipes()
        pending = audit_contracts(publish=True)
        db = connect()
        migrate(db)
        recover(db)
        if once:
            local_pass(db, pending)
            pending = audit_contracts(publish=True)
        write_contracts(pending)
        stop = threading.Event()
        busy = set()
        lanes = LANES if once else LANES + ("free",)*(len(workers.FREE)-1)
        with ThreadPoolExecutor(len(lanes)) as pool:
            jobs = [pool.submit(loop, lane, once, stop, busy) for lane in lanes]
            try:
                if not once and any(rule.get("local") for rule in pending.values()):
                    local_pass(db, pending)
                    write_contracts(audit_contracts(publish=True))
                while not all(job.done() for job in jobs):
                    for job in jobs:
                        if job.done():
                            job.result()
                    time.sleep(0.5)
                for job in jobs:
                    job.result()
            finally:
                stop.set()


def supervise():
    failures = []
    while True:
        proc = subprocess.Popen([sys.executable, "-u", "-m", "tools.port.automation", "run"],
                                cwd=ROOT)
        try:
            code = proc.wait()
        except KeyboardInterrupt:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=10)
            return 130
        if code in (0, 2, 130, -signal.SIGINT, -signal.SIGTERM, -signal.SIGHUP):
            return code
        now = time.monotonic()
        failures = [stamp for stamp in failures if now-stamp < 1800]
        if len(failures) >= 3:
            print(f"Automation crash loop (last exit {code}); inspect lanes.log.", flush=True)
            return 1
        delay = 15*2**len(failures)
        failures.append(now)
        print(f"Unexpected automation exit {code}; resume in {delay}s.", flush=True)
        time.sleep(delay)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "resume", "stop", "status", "once", "run",
                                           "service", "dry-run", "doctor", "audit", "setup",
                                           "confirm-opencode-reset"))
    action = parser.parse_args(argv).action
    dedicated = ROOT.with_name(ROOT.name+"-automation")
    if ("worktree "+str(dedicated)) in git("worktree", "list", "--porcelain").splitlines():
        print(f"Using lane state in {dedicated}", flush=True)
        os.chdir(dedicated)
        if action not in ("status", "stop") and git("rev-parse", "HEAD", cwd=dedicated) != git("rev-parse", "HEAD"):
            raise RuntimeError("automation checkout is stale; synchronize it before starting")
        os.execv(sys.executable, [sys.executable, "-m", "tools.port.automation", action])
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["PATH"] = str(ROOT / "build/usr/bin")+os.pathsep+os.environ["PATH"]
    if action not in ("status", "stop", "dry-run", "audit"):
        lib = ROOT / "build/usr/lib" / subprocess.check_output(["cc", "-dumpmachine"], text=True).strip()
        if lib.is_dir():
            os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, [str(lib), os.getenv("LD_LIBRARY_PATH")]))
    if action == "confirm-opencode-reset":
        confirm_opencode_reset()
    elif action == "setup":
        setup()
    elif action == "audit":
        audit_contracts()
    elif action == "doctor":
        doctor()
        dry_run(preview_history=True)
    elif action == "dry-run":
        dry_run(preview_history=True)
    elif action in ("start", "resume"):
        subprocess.run(["tmux", "new-session", "-d", "-s", SESSION, "-c", str(ROOT),
                        sys.executable, "-m", "tools.port.automation", "service"], check=True)
        print("Lane log:", OUT / "lanes.log")
    elif action == "stop":
        subprocess.run(["tmux", "send-keys", "-t", SESSION, "C-c"], check=True)
    elif action == "status":
        running = subprocess.run(["tmux", "has-session", "-t", SESSION], stderr=subprocess.DEVNULL)
        print("running" if not running.returncode else "stopped")
        print(status(connect(), pending_contracts() if running.returncode else None, publish=False))
    else:
        if action == "run":
            with (OUT / "lanes.log").open("a") as log:
                os.dup2(log.fileno(), 1)
                os.dup2(log.fileno(), 2)
            print(time.ctime(), "starting account lanes", flush=True)
        try:
            if action == "service":
                return supervise()
            run(action == "once")
        except KeyboardInterrupt:
            print(time.ctime(), "account lanes stopped", flush=True)
        except (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.SubprocessError):
            import traceback
            traceback.print_exc()
            raise SystemExit(2)


if __name__ == "__main__":
    main()
