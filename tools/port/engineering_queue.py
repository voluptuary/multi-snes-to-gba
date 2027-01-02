"""Publish and replay accepted bounded engineering recipes."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import multiprocessing
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.port import engineering_rules as rules


def commit_probe(git, folder, parent, ref, tree, message):
    # Unlike git commit, commit-tree ignores commit.gpgSign. Use Git's own
    # configured key and signer, and never advance the ref if signing fails.
    signing = git("config", "--type=bool", "--default=false", "--get", "commit.gpgSign", cwd=folder)
    options = ("-S",) if signing == "true" else ()
    commit = git("commit-tree", *options, tree, "-p", parent, "-m", message, cwd=folder)
    git("update-ref", ref, commit, parent)
    return commit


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
    if isinstance(rule, rules.ListRule):
        abi["preconditions"] = rule.preconditions
    if isinstance(rule, rules.ComposedRule):
        abi.update(fixed_d=rules.PROBE_D, call_sites=rule.sites, composition=rule.digest)
    if isinstance(rule, rules.WindowRule):
        abi.update(layout=rule.layout.kind, packed=rule.layout.packed, entry_a=rule.layout.bounds,
                   readonly_columns=rule.layout.columns,
                   preconditions="All accesses must fit the declared windows; rejection leaves frame unchanged.")
        if isinstance(rule, rules.DualWindowRule):
            abi["entry_m"] = [8, 16]
        if isinstance(rule, rules.DualIndexRule):
            abi.update(x=[8,16], exit_x=16)
        if rule.layout.kind.startswith("sprite_"):
            abi.update(scope="Isolated sprite buffers, not linked OBJ publication",
                       preconditions="Two buffers, up to one row per priority, bounded eight-step lists.")
        if rule.layout.kind == "sprite_header":
            abi.update(scope="Isolated ROM sprite header and scratch words",
                       preconditions=f"A in 0..{rule.layout.cases//16-1}, four bound words per record.",
                       table=f"${rule.layout.table:06X}")
        if rule.layout.kind == "collision":
            abi.update(preconditions="Y in 0..22, eleven actor columns with 23 elements each.")
        if rule.layout.kind == "terrain":
            abi.update(preconditions=rule.layout.preconditions,
                       readonly_from_word=rule.layout.mutable,
                       scope="Isolated terrain window, including nested scratch and read-only map.")
        if rule.layout.kind == "release_runs":
            abi.update(preconditions="In-range start requires two terminated five-byte runs within 896 bytes.")
        if rule.layout.kind == "spawn":
            abi.update(child_d=0, child_dbr="$00", writer="$C0865F",
                       preconditions="First header of each of 17 shapes, X=script 0..255, "
                       "Y=0..15 or $FFFF with actor ID below 16, or inhibited $FFFF entry. "
                       "Successful bounded allocations and queued descriptors only.")
        if rule.layout.kind == "cell_alloc":
            abi.update(child_d=0, child_dbr="$00", writer="$C0865F",
                       preconditions="A=0..8, X=0..16. Odd dimensions require enough ring space "
                       "and load budget for both copies of each touched row. Queued writes only.")
        if rule.layout.kind == "record_blit":
            abi.update(preconditions="Two runs of 0..8 records at $7E:3002; D+14 points at $7E:3000. "
                       "X=0..80; A plus ten times count <=896. No OBJ publication.")
        if rule.layout.kind == "actor_group":
            abi.update(preconditions="Aligned actor and action offsets below 60 and 140. "
                       "Create A=0..255; append X=actor offset. Rebind requires an active actor, "
                       "X=actor offset ($C09403) or index ($C093F9), and an available action.")
        if isinstance(rule.layout, rules.actor_lists.ListPlan):
            abi.update(preconditions="Even actor offset in 0..58, even action offset in 0..138. "
                       "Traversed chains must reach the requested node or the required terminator.")
            if rule.layout.kind == "remove_index":
                abi.update(preconditions="A=actor index 0..29; active actor must be reachable. "
                           "All traversed action links must be even offsets below 140 or negative.")
            if rule.layout.kind == "stop_actor":
                abi.update(dispatch="$C0952B", actor="D+$88", action="D+$8A")
        if rule.layout.kind == "shift_x8":
            abi.update(x=8, exit_x=8, exit_m="same as entry",
                       preconditions="X and Y are bytes. Third argument is Y | (M8 << 8).")
        if rule.layout.kind in ("divide8", "remainder8", "signed_shift8"):
            abi.update(x=8, exit_x=8, preconditions="X and Y are bytes. Full 16-bit B:A supplied.")
        if rule.layout.kind in ("blank", "blank_clear"):
            abi.update(scope="One idle SNES NMI, state and ordered writes; no GBA wait timing",
                       preconditions="Empty queues, no fade or DMA, callback inhibited.")
        if rule.layout.kind == "action":
            abi.update(dispatch="$C0952B", preconditions="Even D+$88 in 0..58; isolated RTS probe.")
        if rule.layout.kind == "action_return":
            abi.update(dispatch="$C0952B",
                       preconditions="Even actor/action offsets in 0..58 and 0..138. Nonempty stack "
                       "at $7E:3000, top between record width and 16. Traversals must reach their target.")
        if rule.layout.kind in ("action_insert", "action_long", "action_pair"):
            abi.update(dispatch="$C0952B", preconditions="Y in 0..12, script at $7E:3000. "
                       "Pair selector 0..7 or distinct even list offsets 0..138 and negative empty head.")
        if rule.layout.kind == "action_pop":
            abi.update(preconditions="Negative free head or even offset in 0..138.")
        if rule.layout.kind == "reserve":
            abi.update(preconditions="Immediate successful allocation only; no interrupt-dependent retry.")
        if rule.layout.kind == "command_ring":
            abi.update(preconditions="Nonzero command requires an 8-slot cursor in 0..7.",
                       writes_when="Only when the low byte of A is zero.")
        if rule.layout.kind in ("scroll", "erase_current"):
            abi.update(preconditions="Four records, width 1..8, height 2/4/6, tile base $3000. "
                       "Current row must fit for erase.")
        if rule.layout.kind == "color_ticks":
            abi.update(preconditions="Four groups of 45 channels. Divisor 1..32767; residuals and "
                       "increments below divisor. Returned state only, not palette timing.")
        if rule.layout.kind == "sprite_budget":
            abi.update(preconditions="At most eight indices in 1..32. Mapped cost indices in 1..32.")
        if rule.layout.kind == "scale_color":
            abi.update(preconditions="A=color, X=level. X=50 keeps all 16 bits; X>50 returns white.")
        if rule.layout.kind == "scale_palette":
            abi.update(preconditions="A=level, D+14 points to 256 words at $7E:3000.")
        if rule.layout.kind == "palette_steps":
            abi.update(preconditions="A=1..8, X=group mask, Y=$3000. All 256 colors, no frame timing.")
        if rule.layout.kind == "measure":
            abi.update(indirect_columns="Four 130-byte windows from the four bound font pointers.")
        if rule.layout.kind == "fade":
            abi.update(preconditions="A.low >= 8, X in 1..2, bounded controller countdown on delay.")
        if rule.layout.kind in ("poll", "delay", "row_clear", "fade"):
            abi.update(child_d=0, child_dbr="$00",
                       scope="Isolated post-wait state; no HAL or VBlank timing proof")
        if rule.layout.kind in ("enqueue", "queue", "queue_x", "queue_y"):
            abi.update(preconditions="Queued descriptor only; no DMA, waiting for space or full ring.")
            if rule.sites:
                abi.update(child_d=0, child_dbr="$00")
        if rule.layout.uses_sram:
            abi.update(sram_bytes=8192, scope="Isolated full save comparison, not cartridge persistence")
    if isinstance(rule, rules.StrideRule):
        abi.update(layout=rule.layout.kind, stride=rule.layout.step, count=rule.layout.count,
                   preconditions=rule.layout.preconditions)
    if isinstance(rule, rules.RecordRule):
        abi.update(layout=rule.layout.kind, packed=rule.layout.packed, forwarded=rule.layout.forwarded,
                   sentinel=rule.layout.guarded or rule.layout.kind == "chain",
                   preconditions="Active selector and mapped index 0..7; chains acyclic, nodes 0..7, end $FFFF.")
    stem = f"port/probes/engineering/{rule.lane}_{rule.start:06x}_{'_'.join(games)}"
    git("read-tree", parent, cwd=folder)
    for ext, content in ((".c", "#include <stdint.h>\n"+code), (".json", json.dumps(abi, indent=2)+"\n")):
        blob = git("hash-object", "-w", "--stdin", data=content, cwd=folder)
        git("update-index", "--add", "--cacheinfo", f"100644,{blob},{stem}{ext}", cwd=folder)
    tree = git("write-tree", cwd=folder)
    if tree == git("rev-parse", parent+"^{tree}"):
        return parent
    return commit_probe(git, folder, parent, ref, tree,
                        f"{rule.lane} ${rule.start:06X}: isolated {'/'.join(games)} comparisons")


def init_comparisons(images, bounded):
    global comparison_inputs
    comparison_inputs = images, bounded


def compare_title(game, rule, code, answer):
    images, bounded = comparison_inputs
    with TemporaryDirectory(prefix="eb-comparison-") as tmp:
        return bounded(120, rules.verify_with_controls, Path(tmp), game,
                       images[game], rule, code, answer)


class RecipeMismatch(RuntimeError):
    """A specific recipe disagreed with a source call, not a broken harness."""
    def __init__(self, key, title, error):
        super().__init__(f"{title} recipe comparison failed: {error}")
        self.key = key


class Engineering:
    """Replay accepted bounded recipes through the source comparison only."""
    def __init__(self, db, ref, images, candidates, worktree, bounded, git, report):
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
            for rule, games in grouped.items():
                key = sha256(repr((rule, games)).encode()).hexdigest()
                self.tasks[key] = rule, games
                db.execute("insert or ignore into engineering(id,lane,address,games,priority) values(?,?,?,?,?)",
                           (key, rule.lane, rule.start, ",".join(games), 0))
            if set(self.tasks) != {k for k, in db.execute("select id from engineering")}:
                raise RuntimeError("engineering inventory changed; refresh required")

    def verify(self, key, rule, games, answer, pending=None):
        code = rule.render(answer)
        evidence = {}
        title = f"{rule.lane} ${rule.start:06X}"
        self.report(self.db, f"Verifying {title} on {', '.join(games)}")
        parent = self.git("rev-parse", self.ref)
        revision, error = "", ""
        with self.worktree(parent) as folder:
            for game in games:
                if pending is None:
                    state, result = self.bounded(120, rules.verify_with_controls, folder, game,
                                                 self.images[game], rule, code, answer)
                else:
                    state, result = pending[game].result()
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
        with self.db:
            if not error:
                self.db.execute("insert or replace into recipes values(?,?)", (key, answer))
            else:
                self.db.execute("delete from recipes where id=?", (key,))
            self.db.execute("update engineering set status=?,diagnostic=?,cases=?,evidence=?,revision=?,"
                            "answer='' where id=?", ("pending" if error else "probe passed", error,
                            0 if error else sum(v["cases"] for v in evidence.values()),
                            json.dumps(evidence), revision, key))
        print(title, "recipe replay", "failed" if error else "verified", error or revision, flush=True)
        if error:
            raise RecipeMismatch(key, title, error)

    def replay(self, workers=1, first=None):
        jobs = [(key, answer) for key, answer in self.db.execute("select id,answer from recipes order by id")
                if key in self.tasks]
        if first is not None:
            if first not in dict(jobs):
                raise RuntimeError("candidate missing from replay")
            self.verify(first, *self.tasks[first], dict(jobs)[first])
            jobs = [(key, answer) for key, answer in jobs if key != first]
        if workers == 1 or not jobs:
            for key, answer in jobs:
                self.verify(key, *self.tasks[key], answer)
            return
        with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("fork"),
                                 initializer=init_comparisons, initargs=(self.images, self.bounded)) as pool:
            pending = {}
            try:
                for key, answer in jobs:
                    rule, games = self.tasks[key]
                    code = rule.render(answer)
                    pending[key] = {game: pool.submit(compare_title, game, rule, code, answer)
                                    for game in games}
                for key, answer in jobs:
                    self.verify(key, *self.tasks[key], answer, pending.pop(key))
            finally:
                for group in pending.values():
                    for future in group.values():
                        future.cancel()
