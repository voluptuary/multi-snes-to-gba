import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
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
RECIPES = "port/recipes.json"
B_HOME = Path.home() / ".codex-b"


def contracts():
    groups = {}
    blockers = {}
    for game, image in batch.verified_images():
        graph = batch.analyze(image)
        units, summary = batch.discover(image, graph, include_heuristic=False)
        rows = list(batch.inventory(image, graph, units, summary, batch.discover_transfers(image, graph)))
        for addr, *_, reason in rows:
            blockers[game, addr] = batch._blocker_key(addr, reason)
        for rule in batch.engineering_rules.discover(image, graph, rows):
            groups.setdefault(rule, []).append(game)
    result = {}
    for rule, games in groups.items():
        key = sha256(repr((rule, games)).encode()).hexdigest()
        for game in games:
            result[blockers[game, rule.start]] = dict(id=key, inputs=rule.inputs, outputs=rule.outputs,
                                                       prompt=rule.prompt(""))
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
            db.execute("insert or ignore into cards(id,lane,state) values(?,?,'ready')", (key, lane))
            row = db.execute("update cards set state='running' where id=? and lane=? and state='ready' "
                             "and due<=? returning failures,reason", (key, lane, now)).fetchone()
            if row:
                return card, *row


def finish(db, key, reason, delay=0, revision=None):
    with db:
        db.execute("update cards set failures=failures+?, reason=?, due=?,revision=?,state=case "
                   "when ? is not null then 'merged' when failures+?>=3 then 'parked' else 'ready' end "
                   "where id=?", (int(not delay and not revision), reason[:400], time.time()+delay,
                                  revision, revision, int(not delay and not revision), key))


def status(db, known=None):
    with LOCK:
        path = ROOT / "STATUS.md"
        head = path.read_text().split("## Account lanes")[0] if path.exists() else "# Routine batch"
        lines = [head.rstrip(), "", "## Account lanes"]
        if known is None and (OUT / "contracts.json").exists():
            known = json.loads((OUT / "contracts.json").read_text())
        if known is not None and (OUT / "task-cards.jsonl").exists():
            cards = (OUT / "task-cards.jsonl").read_text().splitlines()
            supported = sum(json.loads(line)["blocker"] in known for line in cards)
            lines += ["", f"{supported} cards with verification contracts, "
                      f"{len(cards)-supported} analysis-only cards excluded from premium lanes."]
        for lane in ("codex", "opencode"):
            lines += ["", "### "+lane, ""]
            account = db.execute("select due,reason from accounts where lane=?", (lane,)).fetchone()
            if account and account[0] > time.time():
                lines.append(account[1]+" until "+time.ctime(account[0]))
            for key, state, failures, reason in db.execute(
                    "select id,state,failures,reason from cards where lane=? order by rowid desc limit 3", (lane,)):
                if state == "ready" and known is not None and key not in known:
                    state = "excluded from premium queue"
                lines.append(f"- {key} | {state} | {failures} failures | {reason or ''}")
        tmp = path.with_suffix(".lanes.tmp")
        tmp.write_text("\n".join(lines)+"\n")
        tmp.replace(path)


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd,
                                   text=True, stderr=subprocess.PIPE).strip()


@contextmanager
def checkout(base):
    with TemporaryDirectory(prefix="eb-card-") as tmp:
        tree = Path(tmp) / "tree"
        git("worktree", "add", "--detach", "-q", str(tree), base)
        try:
            for name in ("tools/bin", "build/inputs/EarthBound (USA).sfc", "build/inputs/Mother 1+2 (Japan).gba",
                         "build/Patches070326.zip", "build/tebc-start.jpg"):
                src, dst = ROOT / name, tree / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
                for path in [dst, *dst.rglob("*")]:
                    if path.is_file():
                        path.chmod(path.stat().st_mode & ~0o222)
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


def gates(tree, log, collection=False):
    with log.open("ab") as stream:
        for command in (["make"], ["make", "-C", "port", "contracts"], ["git", "diff", "--check", "HEAD"],
                        [sys.executable, "-m", "unittest", "discover", "-s", "tools/port", "-t", "."],
                        *([["make", "collection-check"]] if collection else []),
                        [sys.executable, "-m", "tools.port.routine_batch", "--replay"]):
            subprocess.run(command, cwd=tree, check=True, stdout=stream, stderr=subprocess.STDOUT,
                           timeout=5400)
    return verified(tree)


def integrate(base, key, answer, before, log):
    with checkout(base) as tree:
        path = tree / RECIPES
        recipes = json.loads(path.read_text())
        if key in recipes:
            raise ValueError("already integrated")
        recipes[key] = answer
        path.write_text(json.dumps(recipes, indent=2, sort_keys=True)+"\n")
        after = gates(tree, log)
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
        git("commit", "-m", "Verify bounded recipe "+key, cwd=tree)
        candidate = git("rev-parse", "HEAD", cwd=tree)
        with MERGE:
            parent = git("rev-parse", BRANCH)
            if "branch refs/heads/"+BRANCH in git("worktree", "list", "--porcelain"):
                raise ValueError("integration checked out")
            with checkout(parent) as merge:
                git("cherry-pick", candidate, cwd=merge)
                merged = gates(merge, log, collection=True)
                current = verified(ROOT)
                if not current < merged or not after <= merged:
                    raise ValueError("coverage loss during merge")
                revision = git("rev-parse", "HEAD", cwd=merge)
                for name in ("replay.sqlite", "task-cards.jsonl"):
                    tmp = OUT / (name+".new")
                    shutil.copyfile(merge / "build/routine-batch" / name, tmp)
                (OUT / "merging").write_text(revision)
                git("update-ref", "refs/heads/"+BRANCH, revision, parent)
                complete_merge()
                return revision


def complete_merge():
    journal = OUT / "merging"
    if journal.exists():
        with LOCK:
            if journal.read_text() == git("rev-parse", BRANCH):
                for name in ("replay.sqlite", "task-cards.jsonl"):
                    tmp = OUT / (name+".new")
                    if tmp.exists():
                        tmp.replace(OUT / name)
            journal.unlink()


def request(lane, model, prompt, home):
    with batch.worker_worktree(BRANCH) as folder:
        return workers.proposal(folder, model, lane+" card", prompt, codex_home=home)


def budget(db, lane, model, home):
    now = time.time()
    row = db.execute("select due from accounts where lane=?", (lane,)).fetchone()
    if row and row[0] > now:
        return row[0]
    fallback = 0
    for window, cap, _ in workers.usage(db, model, now):
        if cap <= 0:
            return now+900
        row = db.execute("select started from calls where game=? and model=? and outcome!='refused' "
                         "and started>? order by started desc limit 1 offset ?",
                         (lane, model, now-window, cap-1)).fetchone()
        if row:
            fallback = max(fallback, row[0]+window)
    if home:
        live = routine_limits.live(workers.codex.CLI, home, now)
        if live is not None:
            return live
    return fallback


def pause(db, lane, due, reason):
    with db:
        db.execute("insert or replace into accounts values(?,?,?)", (lane, due, reason))


def call(db, lane, model, prompt, home):
    with db:
        row = db.execute("insert into calls values(?,?,0,?,'running')",
                         (model, lane, time.time())).lastrowid
    state, detail = request(lane, model, prompt, home)
    with db:
        db.execute("update calls set outcome=? where rowid=?", (state, row))
    return state, detail


def attempt(db, lane, item, home, models):
    card, failures, diagnostic = item
    blocker = card["blocker"]
    model = models[2 if failures >= 2 else 1]
    due = budget(db, lane, model, home)
    if due > time.time():
        pause(db, lane, due, "reserve or fallback cap")
        finish(db, blocker, "waiting for quota", max(1, due-time.time()))
        return
    with LOCK:
        base = git("rev-parse", BRANCH)
        before = verified(ROOT)
        contract = json.loads((OUT / "contracts.json").read_text()).get(blocker)
    if not contract:
        finish(db, blocker, "contract unavailable", delay=900)
        return
    prompt = contract["prompt"]
    if diagnostic:
        prompt += "\nPrevious result: "+diagnostic
    with checkout(base) as tree:
        state, detail = call(db, lane, model, prompt, home)
        if git("status", "--porcelain", cwd=tree):
            raise ValueError("unexpected worker diff")
    if state in ("limit", "timeout", "transient", "disabled"):
        delay = float(detail) if state != "disabled" else 900
        pause(db, lane, time.time()+delay, state)
        finish(db, blocker, state, delay)
        return
    if state != "answer":
        finish(db, blocker, state)
        return
    answer = json.loads(detail.strip().removeprefix("```json").removesuffix("```"))
    if not isinstance(answer, dict) or set(answer) != set(contract["outputs"]):
        raise ValueError("invalid output set")
    for expression in answer.values():
        batch.engineering_rules.expression(expression, contract["inputs"])
    revision = integrate(base, contract["id"], answer, before, OUT / (lane+".log"))
    finish(db, blocker, "verified", revision=revision)


def notes(stop):
    folder = ROOT / "build/notes"
    folder.mkdir(exist_ok=True)
    while not stop.is_set():
        with LOCK:
            cards = [json.loads(line) for line in (OUT / "task-cards.jsonl").read_text().splitlines()]
            known = json.loads((OUT / "contracts.json").read_text())
        for model in workers.FREE:
            if stop.is_set():
                return
            for card in cards:
                key = card["blocker"]
                path = folder / (sha256((key+model).encode()).hexdigest()+".txt")
                if path.exists():
                    continue
                contract = known.get(key)
                prompt = contract["prompt"] if contract else "Give a bounded analysis in 100 words. "+key
                try:
                    state, answer = request("notes", model, prompt, None)
                    if state == "answer":
                        if contract:
                            obj = json.loads(answer)
                            if not isinstance(obj, dict) or set(obj) != set(contract["outputs"]):
                                break
                            for value in obj.values():
                                batch.engineering_rules.expression(value, contract["inputs"])
                        path.write_text(key+"\n"+answer[:8192])
                except (ValueError, OSError, RuntimeError, workers.TemporaryFailure, subprocess.SubprocessError):
                    pass
                break
        stop.wait(900)


def loop(lane, once, stop):
    db = connect()
    home = workers.codex.HOME if lane == "codex" else B_HOME if B_HOME.is_dir() else None
    models = workers.CODEX if home else workers.GPT
    while not stop.is_set():
        with LOCK:
            cards = [json.loads(line) for line in (OUT / "task-cards.jsonl").read_text().splitlines()]
            row = db.execute("select due from accounts where lane=?", (lane,)).fetchone()
            delay = max(0, row[0]-time.time()) if row else 0
            item = None if delay else claim(db, lane, cards, time.time())
        if item:
            status(db)
            print(lane, "claimed", item[0]["blocker"], flush=True)
            try:
                attempt(db, lane, item, home, models)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError,
                    workers.TemporaryFailure) as exc:
                reason = type(exc).__name__
                if isinstance(exc, subprocess.CalledProcessError):
                    reason = "merge conflict" if "cherry-pick" in exc.cmd else "failed gate: "+str(exc.cmd[0])
                elif isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
                    reason = str(exc)[:400]
                finish(db, item[0]["blocker"], reason)
            state, reason = db.execute("select state,reason from cards where id=?",
                                       (item[0]["blocker"],)).fetchone()
            print(lane, state, reason, flush=True)
        if item and not once:
            row = db.execute("select reason from cards where id=? and state='parked'",
                             (item[0]["blocker"],)).fetchone()
            if row and budget(db, lane, models[0], home) <= time.time():
                try:
                    state, result = call(db, lane, models[0], "Summarize this failed card log in one sentence. "
                                         +item[0]["blocker"]+" "+row[0], home)
                    if state == "answer":
                        folder = ROOT / "build/notes"
                        folder.mkdir(exist_ok=True)
                        (folder / f"{lane}-{time.time_ns()}.txt").write_text(result[:2048])
                    elif state == "limit":
                        pause(db, lane, time.time()+result, state)
                except (OSError, RuntimeError, workers.TemporaryFailure, subprocess.SubprocessError):
                    pass
        status(db)
        if once:
            return
        stop.wait(min(60, delay) if delay else 2 if item else 60)


def recover(db):
    with db:
        db.execute("update cards set state='ready',reason='interrupted' where state='running'")
        db.execute("update calls set outcome='interrupted' where outcome='running'")


def pending_contracts():
    accepted = json.loads(git("show", BRANCH+":"+RECIPES))
    return {k: row for k, row in contracts().items() if row["id"] not in accepted}


def dry_run():
    db = connect(memory=True)
    path = OUT / "lanes.sqlite"
    if path.exists():
        with sqlite3.connect(path.as_uri()+"?mode=ro", uri=True) as source:
            source.backup(db)
    known = pending_contracts()
    cards = [json.loads(line) for line in (OUT / "task-cards.jsonl").read_text().splitlines()]
    count = sum(card["blocker"] in known for card in cards)
    print(f"{count}/{len(cards)} supported, {len(cards)-count} excluded from premium lanes")
    now = time.time()
    for lane in ("codex", "opencode"):
        if db.execute("select 1 from accounts where lane=? and due>?", (lane, now)).fetchone():
            print(lane, "cooling down")
            continue
        item = claim(db, lane, cards, now, known)
        print(lane, item[0]["blocker"] if item else "no eligible card")


def run(once):
    with (OUT / "service.lock").open("a") as lock, (OUT / "lock").open("a") as batch_lock:
        for handle in (lock, batch_lock):
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        complete_merge()
        if "branch refs/heads/"+BRANCH in git("worktree", "list", "--porcelain"):
            raise RuntimeError("detach the integration checkout before starting lanes")
        verified(ROOT)
        pending = pending_contracts()
        tmp = OUT / "contracts.tmp"
        tmp.write_text(json.dumps(pending))
        tmp.replace(OUT / "contracts.json")
        db = connect()
        recover(db)
        stop = threading.Event()
        with ThreadPoolExecutor(3) as pool:
            jobs = [pool.submit(loop, lane, once, stop) for lane in ("codex", "opencode")]
            if not once:
                jobs.append(pool.submit(notes, stop))
            try:
                while not all(job.done() for job in jobs):
                    for job in jobs:
                        if job.done():
                            job.result()
                    time.sleep(0.5)
                for job in jobs:
                    job.result()
            finally:
                stop.set()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "stop", "status", "once", "run", "dry-run"))
    action = parser.parse_args().action
    dedicated = ROOT.with_name(ROOT.name+"-automation")
    if ("worktree "+str(dedicated)) in git("worktree", "list", "--porcelain").splitlines():
        print(f"Using lane state in {dedicated}", flush=True)
        os.chdir(dedicated)
        os.execv(sys.executable, [sys.executable, "-m", "tools.port.agent_lane", action])
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["PATH"] = str(ROOT / "build/usr/bin")+os.pathsep+os.environ["PATH"]
    if action == "dry-run":
        dry_run()
    elif action == "start":
        subprocess.run(["tmux", "new-session", "-d", "-s", SESSION, "-c", str(ROOT),
                        sys.executable, "-m", "tools.port.agent_lane", "run"], check=True)
        print("Lane log:", OUT / "lanes.log")
    elif action == "stop":
        subprocess.run(["tmux", "send-keys", "-t", SESSION, "C-c"], check=True)
    elif action == "status":
        running = subprocess.run(["tmux", "has-session", "-t", SESSION], stderr=subprocess.DEVNULL)
        print("running" if not running.returncode else "stopped")
        status(connect(), pending_contracts() if running.returncode else None)
        print((ROOT / "STATUS.md").read_text().split("## Account lanes")[-1])
    else:
        if action == "run":
            with (OUT / "lanes.log").open("a") as log:
                os.dup2(log.fileno(), 1)
                os.dup2(log.fileno(), 2)
            print(time.ctime(), "starting account lanes", flush=True)
        try:
            run(action == "once")
        except KeyboardInterrupt:
            print(time.ctime(), "account lanes stopped", flush=True)


if __name__ == "__main__":
    main()
