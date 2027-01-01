"""Two durable engineering lanes under the existing scheduler's single writer lock."""
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import subprocess
import time

from tools.port import engineering_rules as rules
from tools.port import routine_workers as workers


def publish(git, folder, parent, ref, rule, code, games, evidence):
    """Publish only regenerated C and trusted ABI/evidence metadata, never worker files."""
    abi = dict(entry=f"${rule.start:06X}", lane=rule.lane, games=games,
               scope="isolated Thumb; not linked gameplay", entry_m=8 if rule.m8 else 16,
               exit_m=8 if rule.exit_m8 else 16, x=16, dbr="$7E", pbr=f"${rule.start >> 16:02X}", ret=rule.ret,
               words=rule.words, index=rule.index, index_max=rule.index_limit,
               index_offset_max={"a*2": 2, "a*4": 4}.get(rule.index, 1)*rule.index_limit
               if rule.index else None,
               fill=rule.fill, writes=rule.effects, comparisons=evidence)
    if rule.countdown:
        abi["preconditions"] = "D+$7B bit 14 set, D+$81 != 1. Other paths return $FFFF unsupported."
    stem = f"port/probes/engineering/{rule.lane}_{rule.start:06x}_{'_'.join(games)}"
    git("read-tree", parent, cwd=folder)
    for ext, content in ((".c", "#include <stdint.h>\n"+code), (".json", json.dumps(abi, indent=2)+"\n")):
        blob = git("hash-object", "-w", "--stdin", data=content, cwd=folder)
        git("update-index", "--add", "--cacheinfo", f"100644,{blob},{stem}{ext}", cwd=folder)
    tree = git("write-tree", cwd=folder)
    if tree == git("rev-parse", parent+"^{tree}"):
        return parent
    commit = git("commit-tree", tree, "-p", parent, "-m",
                 f"{rule.lane} ${rule.start:06X}: isolated {'/'.join(games)} comparisons", cwd=folder)
    git("update-ref", ref, commit, parent)
    return commit


class Engineering:
    def __init__(self, db, ref, images, candidates, worktree, bounded, git, report, unlocks=None):
        self.db, self.ref, self.images = db, ref, images
        self.worktree, self.bounded, self.git, self.report = worktree, bounded, git, report
        self.tasks = {}
        self.digests = {game: sha256(image).hexdigest() for game, image in images.items()}
        grouped = {}
        for game, by_address in candidates.items():
            for rule in by_address.values():
                grouped.setdefault(rule, []).append(game)
        with db:
            db.execute("""create table if not exists engineering(
                id text primary key, lane text, address integer, games text, priority integer,
                status text default 'pending', model text default '', answer text default '',
                diagnostic text default '', cases integer default 0, evidence text default '',
                revision text default '', reservation integer)""")
            db.execute("create table if not exists recipes(id text primary key, answer text)")
            db.execute("update engineering set status='pending' where status='requesting'")
            for rule, games in grouped.items():
                key = sha256(repr((rule, games)).encode()).hexdigest()
                self.tasks[key] = rule, games
                unlock = (unlocks or {}).get(rule.start, 0)
                priority = (-unlock, 0 if rule.start in rules.PRIORITY.values() else (
                    1 if rule.start == 0xc0b039 else 2+len(rule.instructions)))
                db.execute("insert or ignore into engineering(id,lane,address,games,priority) values(?,?,?,?,?)",
                           (key, rule.lane, rule.start, ",".join(games), priority[0]*1000 + priority[1]))
            if unlocks is not None:
                for rule, _ in grouped.items():
                    unlock = unlocks.get(rule.start, 0)
                    priority = (-unlock, 0 if rule.start in rules.PRIORITY.values() else (
                        1 if rule.start == 0xc0b039 else 2+len(rule.instructions)))
                    db.execute("update engineering set priority=? where address=? and lane=?",
                               (priority[0]*1000 + priority[1], rule.start, rule.lane))
            if set(self.tasks) != {k for k, in db.execute("select id from engineering")}:
                raise RuntimeError("engineering inventory changed; refresh required")
        self.last = None
        self.accepted = False

    def settle_verification(self):
        """Finish journaled answers before a long scalar compiler sweep."""
        while self.db.execute("select 1 from engineering where status='verifying' limit 1").fetchone():
            if not self.turn()[0]:
                raise RuntimeError("engineering verification stalled")

    def turn(self):
        """Run one model or verification step, returning the earliest shared wake time."""
        db = self.db
        wake = []
        requests = {}
        jobs = db.execute("select id,status,answer,diagnostic,model,reservation from engineering "
                          "where status in ('pending','verifying') "
                          "order by status!='verifying',lane=?,priority,address,id", (self.last or "",)).fetchall()
        for key, state, answer, diagnostic, model, reservation in jobs:
            rule, games = self.tasks[key]
            lane, addr = rule.lane, rule.start
            if state == "verifying":
                self.verify(key, rule, games, answer, model, reservation)
                return True, 0
            cache = db.execute("select answer from recipes where id=?", (key,)).fetchone()
            if cache or addr in rules.SEEDS:
                if requests:
                    break
                model = "recipe-cache" if cache else "control"
                answer = cache[0] if cache else json.dumps(rules.SEEDS[addr])
                with db:
                    db.execute("update engineering set status='verifying',model=?,answer=?,reservation=null "
                               "where id=?", (model, answer, key))
                self.last = lane
                return True, 0
            model, until = workers.choose(db, lane, addr, time.time())
            if not model:
                if until:
                    wake.append(until)
                else:
                    with db:
                        db.execute("update engineering set status='blocked',diagnostic=? where id=?",
                                   (diagnostic or "no authorized route remaining", key))
                continue
            provider = "codex" if model in workers.CODEX else "opencode"
            if provider in requests or any((other.lane, other.start) == (lane, addr)
                                           for _, other, *_ in requests.values()):
                continue
            self.last = lane
            with db:
                reservation = db.execute("insert into calls values(?,?,?,?,'running')",
                                         (model, lane, addr, time.time())).lastrowid
                db.execute("update engineering set status='requesting',model=?,reservation=? where id=?",
                           (model, reservation, key))
            title = f"{lane} ${addr:06X}"
            self.report(db, f"Engineering: {model} on {title}")
            requests[provider] = key, rule, diagnostic, model, reservation, title
            if len(requests) == 2:
                break
        if not requests:
            return False, min(wake, default=0)
        with ExitStack() as stack:
            folders = [stack.enter_context(self.worktree(self.git("rev-parse", self.ref)))
                       for _ in requests]
            pool = stack.enter_context(ThreadPoolExecutor(max_workers=2))
            jobs = [(item, pool.submit(workers.proposal, folder, item[3], item[5], item[1].prompt(item[2])))
                    for item, folder in zip(requests.values(), folders)]
            for item, future in jobs:
                self.finish_request(*item, future)
        return True, 0

    def finish_request(self, key, rule, diagnostic, model, reservation, title, future):
        db = self.db
        try:
            state, value = future.result()
        except (workers.TemporaryFailure, ConnectionError, subprocess.TimeoutExpired):
            state, value = "transient", 30
        if state == "answer":
            try:
                rule.render(value)
            except ValueError as exc:
                state, value = "failed", str(exc)
        with db:
            if state == "answer":
                db.execute("update engineering set status='verifying',answer=? where id=?", (value, key))
            else:
                db.execute("update calls set outcome=? where rowid=?", (state, reservation))
                if state in ("transient", "limit", "timeout"):
                    workers.cooldown(db, model, state, value)
                elif state == "disabled":
                    db.execute("update models set disabled=? where model=?", (value, model))
                elif state in ("failed", "refused"):
                    diagnostic = str(value)
                else:
                    raise RuntimeError(f"unexpected engineering outcome {state}")
                db.execute("update engineering set status='pending',diagnostic=? where id=?", (diagnostic, key))
        print(title, model, state, flush=True)

    def verify(self, key, rule, games, answer, model, reservation):
        code = rule.render(answer)
        evidence = {}
        title = f"{rule.lane} ${rule.start:06X}"
        self.report(self.db, f"Verifying {title} on {', '.join(games)}")
        parent = self.git("rev-parse", self.ref)
        revision, error = "", ""
        # The provider is gone. No worker filesystem survives into verification.
        with self.worktree(parent) as folder:
            for game in games:
                state, result = self.bounded(120, rules.verify_with_controls, folder, game,
                                             self.images[game], rule, code, answer)
                if state != "verified":
                    raise RuntimeError(f"{title} verification infrastructure {state}: {result}")
                ok, detail = result
                if not ok:
                    error = detail
                    break
                count, digest, links, negative = detail
                if not count:
                    raise RuntimeError(f"{title}: missing reference coverage")
                evidence[game] = dict(input=self.digests[game], thumb=digest, cases=count,
                                      adapter_links=links, negative_control=negative)
            if not error:
                revision = publish(self.git, folder, parent, self.ref, rule, code, games, evidence)
        if error and model == "control":
            raise RuntimeError(f"engineering control failed: {error}")
        outcome = "failed" if error else "verified"
        previously_accepted = self.db.execute(
            "select 1 from recipes where id=?", (key,)).fetchone() is not None
        with self.db:
            if reservation is not None:
                self.db.execute("update calls set outcome=? where rowid=?", (outcome, reservation))
            if not error:
                if not previously_accepted and model not in ("recipe-cache", "control"):
                    self.accepted = True
                self.db.execute("insert or replace into recipes values(?,?)", (key, answer))
            else:
                self.db.execute("delete from recipes where id=?", (key,))
            self.db.execute("update engineering set status=?,diagnostic=?,cases=?,evidence=?,revision=?,"
                            "answer='' where id=?", ("pending" if error else "probe passed", error,
                            0 if error else sum(v["cases"] for v in evidence.values()),
                            json.dumps(evidence), revision, key))
        print(title, model, outcome, error or revision, flush=True)

    def replay(self):
        self.settle_verification()
        rows = self.db.execute("select id,answer from recipes order by id").fetchall()
        for key, answer in rows:
            if key in self.tasks:
                self.verify(key, *self.tasks[key], answer, "recipe-cache", None)

    def refresh_once(self, refresh):
        if self.accepted and refresh:
            self.accepted = False
            refresh(force=True)
