"""Local, deterministic ARM7TDMI routine queue with optional isolated workers."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
import csv
from collections import Counter, defaultdict
from contextlib import contextmanager
from fcntl import flock, LOCK_EX, LOCK_NB
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from tools.disasm.opcodes import TERMINATORS
from tools.port.earthbound_profile import analyze
from tools.port import routine_workers as workers
from tools.port import engineering_rules, probe_cache
from tools.port.engineering_queue import Engineering
from tools.port.check_transfers import check_transfer
from tools.port.check_sprite_source import check as check_sprite_source
from tools.port.native_transfer import Transfer, discover_transfers, save_bindings
from tools.port.recompile import compare, discover, probe_cases
from tools.port.reset_contracts import ROOT, verified_images
from tools.port.routine_probe import ProbeError
from tools.port.snes_to_gba import compile_objects


BASE = 0xc00000
OUT = ROOT / "build/routine-batch"
STATUS = ROOT / "STATUS.md"
LINKED_ARTIFACTS = ROOT / "build/native"
UNVERIFIED = ("untested", "blocked", "needs framework")
UNRESOLVED_CALLEE = re.compile(r"^\$[0-9A-F]{6} -> \$([0-9A-F]{6}): unresolved callee$")


def inventory(image, graph, units, summary, transfers=None):
    """Walk each known entry without following calls. Sizes count owned CFG bytes."""
    entries = {int(key[1:], 16)-BASE for key in summary["excluded"]} | {
        leaf.start-BASE for leaf, _, _ in units.values()}
    entries.update(int.from_bytes(image[p:p+2], "little") for p in (0xfffc, 0xffea, 0xffee))
    entries.update(int.from_bytes(image[p:p+2], "little") for p in range(0x9558, 0x95f2, 2))
    if image[0x8518:0x851c] == bytes.fromhex("6c200060"):
        entries.add(0x851b)
    parents = defaultdict(set)
    rows = {}
    for start in sorted(entries):
        todo, seen, calls, hardware = [start], set(), set(), set()
        size, complete = 0, True
        while todo:
            pc = todo.pop()
            if pc in seen:
                continue
            seen.add(pc)
            ins = graph.insns.get(pc)
            if not ins:
                complete = False
                continue
            size += ins.size
            if ins.mnem in ("JSR", "JSL"):
                if ins.target is not None:
                    calls.add(BASE+ins.target)
                    parents[ins.target].add(BASE+start)
                else:
                    complete = False
            elif ins.target is not None:
                todo.append(ins.target)
            elif ins.mnem in ("JMP", "JML"):
                complete = False
            elif ins.mode in ("abs", "absx", "absy", "absl", "abslx"):
                reg = ins.operand & 65535
                # Short operands have unknown DBR except in the scalar probe ABI.
                if (not (ins.operand & 0x400000) and
                        (0x2100 <= reg <= 0x2183 or 0x420b <= reg <= 0x420c or
                         0x4300 <= reg <= 0x437f)):
                    hardware.add(f"${reg:04X}")
            if ins.mnem not in TERMINATORS:
                todo.append(pc+ins.size)
        addr = BASE+start
        unit = units.get(f"leaf_{addr:06x}")
        if unit:
            leaf = unit[0]
            # DBR=$7E for admitted scalar routines: short accesses are WRAM.
            hardware = {f"${ins.operand & 65535:04X}" for pc in seen
                        if (ins := graph.insns.get(pc)) and ins.mode in ("absl", "abslx")
                        and not ins.operand & 0x400000 and f"${ins.operand & 65535:04X}" in hardware}
            size = leaf.end-leaf.start
            calls = set(leaf.callees)
        reason = summary["excluded"].get(f"${addr:06X}", "" if unit else "profile root")
        status = "needs framework" if hardware else "pending" if unit else "untested"
        if transfers and addr in transfers:
            if unit or hardware or calls:
                raise RuntimeError(f"conflicting transfer ABI at ${addr:06X}")
            size, status, reason = transfers[addr].end-addr, "pending", "pointer transfer"
        rows[start] = (size if complete or unit else None, sorted(calls), sorted(hardware), status, reason)
    for start, (size, calls, hardware, status, reason) in rows.items():
        yield (BASE+start, size, json.dumps(sorted(parents[start])), json.dumps(calls),
               json.dumps(hardware), status, reason)


def probe(folder, game, image, units, name, broken=False):
    if isinstance(units[name][0], Transfer):
        row = units[name][0]
        machine = compile_objects(folder, {}, {row.start: row})
        path = folder / "reference.sfc"
        path.write_bytes(image)
        count = check_transfer(game, row, (machine,), rebuilt=path)
        if not count:
            raise ProbeError("no transfer cases")
        return count, machine.digest
    if isinstance(units[name][0], engineering_rules.Rule):
        rule, code, answer = units[name]
        if broken:
            code = rule.negative(answer)
        passed, detail = engineering_rules.verify(folder, game, image, rule, code)
        if broken:
            if passed:
                raise ProbeError(f"negative control unexpectedly passed: {detail}")
            raise ProbeError(f"{name}: expected (negative control), got ({detail})")
        if not passed:
            raise ProbeError(detail)
        cases, digest, _links = detail
        return cases, digest
    # Emit only the selected unit and its transitive dependency closure.
    selected = {}

    def visit(key):
        leaf, code, slots = units[key]
        for target in leaf.callees:
            visit(f"leaf_{target:06x}")
        if broken and key == name:
            if "return a;" not in code:
                raise ValueError("negative control not applicable")
            code = code.replace("return a;", "return a ^ 1;")
        selected[key] = leaf, code, slots

    visit(name)
    machine = compile_objects(folder, selected, {})
    leaf, _, slots = selected[name]
    path = folder / "reference.sfc"
    path.write_bytes(image)
    count = compare(game, machine, selected[name], probe_cases(image, leaf, slots), rebuilt=path)
    if not count:
        raise ProbeError("no test data")
    return count, machine.digest


def child(pipe, operation, args):
    os.setsid()
    try:
        if operation is probe:
            # Preserve GCC's actual error for the retry, not just its argv.
            with (args[0] / "compiler.log").open("w") as log:
                os.dup2(log.fileno(), 2)
                result = operation(*args)
        else:
            result = operation(*args)
    except subprocess.CalledProcessError as error:
        path = args[0] / "compiler.log" if operation is probe else None
        diagnostic = path.read_text(errors="replace")[:1500] if path and path.exists() else ""
        pipe.send(("failed", f"CalledProcessError: {diagnostic or error}"))
    except BlockingIOError as error:
        pipe.send(("cooldown", str(error)))
    except Exception as error:
        pipe.send(("failed", f"{type(error).__name__}: {error}"[:2000]))
    else:
        pipe.send(("verified", result))


def bounded(seconds, operation, *args):
    ctx = multiprocessing.get_context("fork")
    reader, writer = ctx.Pipe(False)
    proc = ctx.Process(target=child, args=(writer, operation, args))
    proc.start()
    writer.close()
    try:
        proc.join(seconds)
        if proc.is_alive():
            return "timeout", "worker deadline exceeded"
        if proc.exitcode or not reader.poll():
            return "failed", f"worker exited {proc.exitcode} without result"
        return reader.recv()
    finally:
        if proc.is_alive():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                proc.kill()
            proc.join()
        reader.close()


def limit():
    raise BlockingIOError("simulated local capacity limit")


def preflight(game, image, units):
    # This is a source-side hardware checkpoint, not a verified scalar leaf.
    # collection-check separately rebuilds and exercises both cartridge links.
    sprite = check_sprite_source(game, image)
    print(game, "$C08D92 source only", sprite, flush=True)
    if bounded(5, limit)[0] != "cooldown" or bounded(.1, time.sleep, 10)[0] != "timeout":
        raise RuntimeError("capacity or hang control failed")
    for name in ("leaf_c0851c", "leaf_c10036", "leaf_c1003c"):
        broken = name == "leaf_c1003c"
        with worker_worktree("HEAD") as folder:
            state, result = bounded(60, probe, folder, game, image, units, name, broken)
        if broken:
            if state != "failed" or not all(s in result for s in (name, "expected (", ", got (")):
                raise RuntimeError(f"negative control: {state} {result}")
        elif state != "verified":
            raise RuntimeError(f"positive control: {state} {result}")
        print(game, name, state, result, flush=True)


def git(*args, cwd=ROOT, data=None):
    return subprocess.check_output(["git", *args], cwd=cwd, input=data, text=True, timeout=60).strip()


@contextmanager
def worker_worktree(parent):
    # Keep project config discovery outside the shared checkout. OpenCode
    # evaluates rules in order; only these three exceptions follow deny-all.
    config = {
        "$schema": "https://opencode.ai/config.json",
        "permissions": [
            {"action": "*", "resource": "*", "effect": "deny"},
            {"action": "read", "resource": "context/*", "effect": "allow"},
            {"action": "read", "resource": "routine.c", "effect": "allow"},
            {"action": "edit", "resource": "routine.c", "effect": "allow"},
        ],
    }
    with TemporaryDirectory(prefix="eb-worker-") as tmp:
        folder = Path(tmp) / "job"
        git("worktree", "add", "-q", "--no-checkout", "--detach", str(folder), parent)
        try:
            with (folder / "opencode.json").open("x") as stream:
                json.dump(config, stream, indent=2)
                stream.write("\n")
            (folder / "context").mkdir()
            yield folder
        finally:
            git("worktree", "remove", "--force", str(folder))


def publish(folder, ref, parent, game, unit, cases, digest):
    leaf, code, _ = unit
    if "rom_" in code or "static const" in code:
        return "local only: embedded table"
    if isinstance(leaf, engineering_rules.Rule):
        return "published by engineering with ABI and controls"
    widths = ((8 if leaf.m8 else 16),) if isinstance(leaf, Transfer) else leaf.entry_m
    header = "".join(f"// SRC: ${leaf.start >> 16:02X}:{leaf.start & 65535:04X} | ENTRY M={width} X=16"
                     f" | DBR=$7E PBR=${leaf.start >> 16:02X}\n" for width in widths)
    header += "// Isolated probe ABI\n#include <stdint.h>\n"
    if not isinstance(leaf, Transfer):
        header += "".join(child.signature+";\n" for child in leaf.callees.values())
    path = f"port/probes/{game}/{leaf.start:06x}.c"
    # No git add or hooks on the working checkout. Only this exact C blob
    # can enter the tree; the reference, compiler output and DB never do.
    blob = git("hash-object", "-w", "--stdin", data=header+code, cwd=folder)
    git("read-tree", parent, cwd=folder)
    git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", cwd=folder)
    tree = git("write-tree", cwd=folder)
    if tree == git("rev-parse", parent+"^{tree}"):
        return "already published"
    commit = git("commit-tree", tree, "-p", parent, "-m",
                 f"{game} ${leaf.start:06X}: {cases} probe cases; Thumb {digest}", cwd=folder)
    git("update-ref", ref, commit, parent)
    return commit


def export_inventory(db):
    """List every entry, retaining the first diagnostic and all known direct edges."""
    def edges(raw):
        return ",".join(f"${addr:06X}" for addr in json.loads(raw))

    path = OUT / "routines.tsv"
    stage = path.with_suffix(".tmp")
    with stage.open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("title", "entry", "status", "bytes", "callers", "callees",
                         "hardware", "cases", "thumb_sha256", "reason_or_commit"))
        for game, addr, state, size, parents, calls, hw, count, digest, reason in db.execute(
                "select game,address,status,size,callers,callees,hardware,cases,thumb_sha256,reason "
                "from routines order by status='verified',callees!='[]',size is null,size,address,game"):
            writer.writerow((game, f"${addr:06X}", state, size, edges(parents), edges(calls),
                             ",".join(json.loads(hw)), count, digest, reason))
    stage.replace(path)


def linked_verified(db, folder=None):
    """Current entries covered by passing linked cartridge checks, not probes."""
    folder = Path(folder) if folder is not None else LINKED_ARTIFACTS
    try:
        documents = {name: json.loads((folder / name).read_text()) for name in
                     ("field-check.json", "field-build.json", "live-calls.json",
                      "recompile.json", "collection-check.json")}
    except (OSError, ValueError):
        return set()
    if any(documents[name].get("status") != "passed" for name in
           ("field-check.json", "live-calls.json", "collection-check.json")):
        return set()
    try:
        current = dict(db.execute("select key,value from metadata"))
    except sqlite3.Error:
        return set()
    result = set()
    for game in ("ebbr", "ebgsb"):
        digest = current.get(game)
        game_field = documents["field-build.json"].get(game, {})
        checks = (documents["collection-check.json"].get("inputs", {}).get(game),
                  game_field.get("patch_sha256"),
                  documents["field-check.json"].get("games", {}).get(game, {}).get("patch_sha256"),
                  documents["live-calls.json"].get("games", {}).get(game, {}).get("patch_sha256"),
                  documents["recompile.json"].get("games", {}).get(game, {}).get("patch_sha256"))
        if not digest or any(value != digest for value in checks):
            continue
        entries = {row["entry"] for row in game_field.get("routines", [])}
        entries.update(game_field.get("party_entries", []))
        entries.update(documents["live-calls.json"]["games"][game].get("linked", []))
        transfers = documents["recompile.json"]["games"][game].get("transfers", {})
        if isinstance(transfers, dict):
            entries.update(transfers)
        result.update((game, int(entry[1:], 16)) for entry in entries)
    return result


def _blocker_key(address, reason):
    reason = (reason or "").strip()
    if not reason:
        return f"${address:06X}: unclassified blocker"
    return reason if reason.startswith("$") else f"${address:06X}: {reason}"


def blocker_ranking(db, *, examples=False):
    """Follow unresolved callees to each entry's first blocker, ranked by entries unlocked."""
    rows = {}
    for game, address, status, reason, callees in db.execute(
            "select game,address,status,reason,callees from routines"):
        try:
            links = json.loads(callees or "[]")
        except (TypeError, ValueError):
            links = []
        rows[(game, address)] = (status, reason or "", links)
    memo = {}

    def resolve(game, address, path=frozenset()):
        key = (game, address)
        item = rows.get(key)
        if item is None:
            return f"${address:06X}: missing routine"
        status, reason, links = item
        if status == "verified":
            return None
        if key in path:
            return f"${address:06X}: recursive dependency"
        if key in memo:
            return memo[key]
        match = UNRESOLVED_CALLEE.match(reason)
        if match:
            target = int(match.group(1), 16)
            target_item = rows.get((game, target))
            if target_item is not None and target_item[0] != "verified":
                result = resolve(game, target, path | {key})
            else:
                result = reason
        elif reason == "unverified dependency":
            deps = sorted(callee for callee in links
                          if (game, callee) in rows and rows[(game, callee)][0] != "verified")
            result = resolve(game, deps[0], path | {key}) if deps else _blocker_key(address, reason)
        else:
            result = _blocker_key(address, reason)
        memo[key] = result
        return result

    groups = {}
    for (game, address), (status, reason, _links) in sorted(rows.items()):
        if status not in UNVERIFIED:
            continue
        blocker = resolve(game, address)
        if blocker is None:
            blocker = _blocker_key(address, reason)
        group = groups.setdefault(blocker, {"blocker": blocker, "routines": 0, "titles": Counter()})
        group["routines"] += 1
        group["titles"][game] += 1
        if examples:
            sample = group.setdefault("examples", {}).setdefault(game, [])
            if len(sample) < 3:
                sample.append(f"${address:06X}")
    return sorted(groups.values(), key=lambda group: (-group["routines"], group["blocker"]))


def task_cards(ranking):
    for group in ranking:
        reason = group["blocker"]
        simple = any(key in reason for key in ("unbound read", "unbound byte write", "unsupported M8"))
        yield dict(group, owner="free worker" if simple else "Astra",
                   allowed_files=["routine.c"] if simple else
                   ["tools/port/native_leaf.py", "tools/port/native_calls.py",
                    "tools/port/engineering_rules.py", "tools/port/test_*.py"],
                   test="make collection-recompile collection-check",
                   pass_condition="Strict superset of prior verified (title,address) pairs, no losses. "
                                  "Require nonzero comparisons and passing negative controls.")


_DEFAULT_STATUS = object()


def report(db, note, *, status_path=_DEFAULT_STATUS):
    if status_path is _DEFAULT_STATUS:
        status_path = STATUS
    lines = ["# Native routine batch", "", note, "",
             "Purpose: current isolated routine inventory and batch state.",
             "Isolated Thumb vs SNES9x; not cartridge or full-game verification.",
             "Compiler coverage below is independent of agent results.", ""]
    if db is not None:
        rows = db.execute("select game,address,status,reason from routines").fetchall()
        discovered = {(game, address) for game, address, _, _ in rows}
        isolated = {(game, address) for game, address, state, _ in rows if state == "verified"}
        total, passed = len(discovered), len(isolated)
        linked = linked_verified(db)
        linked_in_inventory = linked & discovered
        covered = isolated | linked_in_inventory
        remaining = len(discovered - covered)
        lines += [f"**Discovered inventory: {passed}/{total} isolated-verified "
                  "(Thumb probes only).**",
                  f"**Linked-verified by current cartridge checks: {len(linked)} entries; "
                  f"{len(linked - discovered)} explicit linked entries are outside the "
                  "discovered inventory.**",
                  f"**Remaining unverified: {remaining}/{total} discovered entries "
                  "(neither isolated-verified nor linked-verified).**"]
        if remaining:
            lines.append("**Not complete: unverified entries remain.**")
        lines += ["All entries and dependencies: `build/routine-batch/routines.tsv`.", ""]
        export_inventory(db)
        lines += [f"{key}: `{value}`  " for key, value in db.execute("select * from metadata")]
        lines += ["", "|Title|Discovered|Isolated-verified|Linked-verified|In both|Remaining unverified|",
                  "|---|---:|---:|---:|---:|---:|"]
        titles = sorted({game for game, _, _, _ in rows})
        for game in titles:
            game_rows = {(g, a) for g, a, _, _ in rows if g == game}
            game_isolated = isolated & game_rows
            game_linked = linked & game_rows
            game_both = game_isolated & game_linked
            game_remaining = len(game_rows - (game_isolated | game_linked))
            lines.append(f"|{game}|{len(game_rows)}|{len(game_isolated)}|"
                         f"{len(game_linked)}|{len(game_both)}|{game_remaining}|")
        lines += ["", "Table linked counts are restricted to the discovered inventory; "
                  "Remaining counts only entries covered by neither scope.", ""]
        lines += ["|Title|State|Routines|Cases|", "|---|---|---:|---:|"]
        for row in db.execute("select game,status,count(*),sum(cases) from routines group by game,status"):
            lines.append("|%s|%s|%d|%d|" % row)
        lines.extend(workers.stats(db))
        for row in db.execute("select game,address,status,reason from routines where status in "
                              "('failed','running','cooldown','blocked')"):
            lines.append("\n%s $%06X %s: %s" % row)
        ranking = blocker_ranking(db, examples=True)
        cards = OUT / "task-cards.jsonl"
        tmp = cards.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(card)+"\n" for card in task_cards(ranking)))
        tmp.replace(cards)
        lines.append("\nRanked task cards: `build/routine-batch/task-cards.jsonl`")
        lines += ["", "## Why entries are not yet testable", "",
                  "First blocker follows unresolved callee chains. Routines unlocked counts "
                  "all title-specific entries that resolve to that blocker, including "
                  "transitive callers; blocked entries are included. Showing the top 12; "
                  "inspect build/routine-batch/routines.tsv for per-entry reasons.", "",
                  "|Rank|First blocker|Routines unlocked|" + "|".join(titles) + "|",
                  "|---:|---|---:|" + "|".join("---:" for _ in titles) + "|"]
        for index, group in enumerate(ranking[:12], 1):
            counts = "|".join(str(group["titles"].get(game, 0)) for game in titles)
            lines.append(f"|{index}|{group['blocker']}|{group['routines']}|{counts}|")
    if status_path is None:
        return
    tmp = Path(status_path).with_suffix(".md.tmp")
    tmp.write_text("\n".join(lines)+"\n")
    tmp.replace(status_path)


def init_probe_pool(game, image, units, fingerprint=None):
    global probe_inputs
    probe_inputs = game, image, units, fingerprint


def run_probe(name):
    game, image, units, fingerprint = probe_inputs
    deadline = 600 if len(units[name][2]) >= 64 else 120
    with TemporaryDirectory(prefix="eb-probe-") as tmp:
        key = sha256((fingerprint+name).encode()).hexdigest() if fingerprint else None
        return probe_cache.cached(OUT / "probe-cache", key,
                                  lambda: bounded(deadline, probe, Path(tmp), game, image, units, name))


def load_recipe_units(db, game, image, transfers):
    """Accepted engineering recipes become compiler-readable probe units."""
    try:
        accepted = db.execute(
            "select e.address,e.games,r.answer from engineering e join recipes r on r.id=e.id "
            "where e.status='probe passed'").fetchall()
    except sqlite3.Error:
        return {}
    if not accepted:
        return {}
    graph = analyze(image)
    units_raw, summary = discover(image, graph, include_heuristic=False)
    rows = list(inventory(image, graph, units_raw, summary, transfers))
    candidates = {r.start: r for r in engineering_rules.discover(image, graph, rows)}
    out = {}
    for addr, games, answer in accepted:
        if game not in games.split(","):
            continue
        rule = candidates.get(addr)
        if rule is None:
            continue
        out[f"rule_{addr:06x}"] = (rule, rule.render(answer), answer)
    return out


def process(db, ref, game, image, units, transfers):
    units = units | {row.name: (row, row.emit(), ()) for row in transfers.values()}
    recipe_units = load_recipe_units(db, game, image, transfers)
    units = units | recipe_units
    if recipe_units:
        names = {int(name.split("_")[1], 16) for name in recipe_units}
        with db:
            db.execute("update routines set status='pending',reason='accepted engineering recipe' "
                       "where game=? and status in ('untested','needs framework','blocked') "
                       "and address in (%s)" % ",".join("?"*len(names)), (game, *sorted(names)))
    rows = db.execute("select address,callees,status from routines where game=? order by size,address",
                      (game,)).fetchall()
    states = {addr: state for addr, _, state in rows}
    pending = {addr: json.loads(calls) for addr, calls, state in rows
               if state in ("pending", "running", "cooldown")}
    count = int(os.environ.get("EB_PROBE_WORKERS", str(min(16, os.cpu_count() or 1))))
    if not 1 <= count <= 16:
        raise ValueError("EB_PROBE_WORKERS must be 1..16")
    active = {}
    retry = {}
    last_report = -float("inf")
    fingerprint = probe_cache.fingerprint(ROOT, game, image, units)
    with ProcessPoolExecutor(count, mp_context=multiprocessing.get_context("fork"),
                             initializer=init_probe_pool, initargs=(game, image, units, fingerprint)) as pool:
        while pending:
            now = time.monotonic()
            for addr, deps in pending.items():
                if len(active) >= count:
                    break
                if states[addr] == "inflight" or retry.get(addr, 0) > now:
                    continue
                if not all(states[d] == "verified" for d in deps):
                    continue
                name = transfers[addr].name if addr in transfers else f"leaf_{addr:06x}"
                if name not in units and f"rule_{addr:06x}" in units:
                    name = f"rule_{addr:06x}"
                with db:
                    db.execute("update routines set status='running' where game=? and address=?", (game, addr))
                states[addr] = "inflight"
                active[pool.submit(run_probe, name)] = addr, name
            if not active:
                if retry:
                    time.sleep(max(0, min(retry.values())-now))
                    continue
                with db:
                    db.executemany("update routines set status='blocked',reason='unverified dependency' "
                                   "where game=? and address=?", [(game, a) for a in pending])
                break
            if now-last_report >= 5:
                report(db, "Running isolated probes.")
                last_report = now
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                addr, name = active.pop(future)
                state, result = future.result()
                cases, digest = 0, ""
                if state == "verified":
                    cases, digest = result
                    parent = git("rev-parse", ref)
                    with worker_worktree(parent) as folder:
                        result = publish(folder, ref, parent, game, units[name], cases, digest)
                if state == "timeout":
                    retries, = db.execute("select timeouts from routines where game=? and address=?",
                                          (game, addr)).fetchone()
                    state = "failed" if retries else "cooldown"
                    db.execute("update routines set timeouts=timeouts+1 where game=? and address=?", (game, addr))
                with db:
                    db.execute("update routines set status=?,reason=?,cases=?,thumb_sha256=? where game=? and address=?",
                               (state, result, cases, digest, game, addr))
                print(game, name, state, cases, result, flush=True)
                states[addr] = state
                if state == "cooldown":
                    retry[addr] = time.monotonic()+30
                else:
                    retry.pop(addr, None)
                    del pending[addr]
    report(db, f"{game} probe sweep complete.")


def watch_key():
    """Wake only on new patched input or committed compiler/discovery changes."""
    paths = ("tools/disasm", "tools/port/earthbound_profile.py", "tools/port/native_leaf.py",
             "tools/port/native_calls.py", "tools/port/native_transfer.py", "tools/port/check_sprite_source.py",
             "tools/port/recompile.py", "tools/port/snes_to_gba.py",
             "tools/port/engineering_rules.py", "tools/port/engineering_queue.py")
    digest = sha256(git("ls-tree", "-r", "HEAD", "--", *paths).encode())
    for name in ("01 EBBR.sfc", "02 EBGSB.sfc", "collection/ebbr/rebuilt.sfc",
                 "collection/ebgsb/rebuilt.sfc"):
        digest.update((ROOT / "build" / name).read_bytes())
    return digest.hexdigest()


def refresh_if_changed(db, initial, force=False):
    if not force:
        current = watch_key()
        if current == initial:
            return
        time.sleep(10)
        if current != watch_key():
            return
    # Preserve the previous audit trail. A new interpreter reloads the
    # compiler and runs both reference gates before dispatch. An accepted
    # engineering fix forces the same inventory rebuild and routine retry.
    stamp = f"{initial}-{time.time_ns()}" if force else initial
    with sqlite3.connect(OUT / f"completed-{stamp}.sqlite") as backup:
        db.backup(backup)
    args = [sys.executable, "-u", "-m", "tools.port.routine_batch", "--run", "--agents", "--continuous"]
    if db.execute("select value from metadata where key='engineering'").fetchone() == ("True",):
        args.append("--engineering")
    os.execv(sys.executable, args)


def watch(db, initial, failed):
    retry = time.monotonic() + 900
    while True:
        report(db, f"Continuous mode: eligible queue exhausted; {failed} agent failures. "
               "Waiting for compiler or input changes. The full inventory is not certified.")
        time.sleep(60)
        refresh_if_changed(db, initial)
        if time.monotonic() >= retry and db.execute("select 1 from models where disabled!=''").fetchone():
            args = [sys.executable, '-u', '-m', 'tools.port.routine_batch', '--resume', '--agents', '--continuous']
            if db.execute("select value from metadata where key='engineering'").fetchone() == ('True',):
                with db:
                    db.execute("update engineering set status='pending' where status='blocked'")
                args.append('--engineering')
            os.execv(sys.executable, args)


def checkpoint(db):
    """Keep the last consistent snapshot; never roll quotas back automatically."""
    stage = OUT / "checkpoint.tmp"
    stage.unlink(missing_ok=True)
    backup = sqlite3.connect(stage)
    try:
        db.backup(backup)
        if backup.execute("pragma quick_check").fetchone() != ("ok",):
            raise RuntimeError("manifest checkpoint integrity failure")
    finally:
        backup.close()
    stage.replace(OUT / "checkpoint.sqlite")



def agent_dispatch(db, ref, images, plans, worktree, bounded, probe, publish, git, report,
                   engineering, refresh):
    """Dispatch agents unless compiler routine probes themselves failed.

    Dependency-blocked routines are a coverage gap, not a compiler failure:
    unrelated jobs and engineering proposals must still proceed.
    """
    failed = db.execute("select count(*) from routines where status='failed'").fetchone()[0]
    if failed:
        raise RuntimeError("compiler checks failed; no agent dispatch")
    checkpoint(db)
    workers.dispatch(db, ref, images, plans, worktree, bounded, probe, publish, git, report,
                     engineering, refresh)
    checkpoint(db)
    failed += db.execute("select count(*) from jobs where status='failed'").fetchone()[0]
    if engineering:
        failed += db.execute("select count(*) from engineering where status='blocked'").fetchone()[0]
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agents", action="store_true")
    parser.add_argument("--continuous", action="store_true")
    parser.add_argument("--engineering", action="store_true", help="enable compiler and hardware proposals")
    mode = parser.add_mutually_exclusive_group(required=True)
    for option in ("preflight", "inventory", "run", "resume", "replay", "self-test"):
        mode.add_argument("--"+option, action="store_true")
    args = parser.parse_args()
    if args.self_test:
        rows = workers.self_test_routes()
        ok = True
        for route, passed, detail in rows:
            status = "PASS" if passed else "FAIL"
            print(f"{status} {route}: {detail}", flush=True)
            ok = ok and passed
        return 0 if ok else 1
    if args.replay:
        args.engineering = True
    if args.engineering and not args.replay and not (args.agents or args.preflight or args.inventory):
        parser.error("--engineering requires --agents, --preflight or --inventory")
    if args.continuous and not (args.agents and (args.run or args.resume)):
        parser.error("--continuous requires --agents and either --run or --resume")
    OUT.mkdir(parents=True, exist_ok=True)
    lock = (OUT / "lock").open("a")
    flock(lock, LOCK_EX | LOCK_NB)
    db = None
    try:
        initial = watch_key() if args.continuous else None
        images = dict(verified_images())
        plans, candidates = {}, {}
        engineering = None
        for game, image in images.items():
            graph = analyze(image)
            units, summary = discover(image, graph, include_heuristic=False)
            if not units or len(units)+len(summary["excluded"]) != summary["direct_targets"]:
                raise RuntimeError(f"{game} incomplete direct target inventory")
            transfers = discover_transfers(image, graph)
            save_bindings(transfers)
            plans[game] = units, list(inventory(image, graph, units, summary, transfers)), transfers
            preflight(game, image, units)
            if args.engineering:
                candidates[game] = {r.start: r for r in engineering_rules.discover(image, graph, plans[game][1])}
                engineering_rules.controls(game, image, candidates[game])
                print(game, "engineering controls passed", Counter(r.lane for r in candidates[game].values()),
                      flush=True)
        if args.preflight:
            return
        fingerprint = sha256()
        for path in sorted((ROOT / "tools").glob("*/*.py")) + [ROOT / "tools/bin/snes9x_libretro.so"]:
            fingerprint.update(path.read_bytes())
        fingerprint.update(subprocess.check_output(["arm-none-eabi-gcc", "--version"]))
        metadata = {game: sha256(image).hexdigest() for game, image in images.items()}
        metadata["tools"] = fingerprint.hexdigest()
        metadata["agents"] = str(args.agents)
        metadata["engineering"] = str(args.engineering)
        key = sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()[:16]
        ref = "refs/heads/verified-routines-"+key
        metadata["branch"] = ref
        if args.replay:
            ref = "refs/heads/verified-routines-replay-" + str(time.time_ns())
            metadata["branch"] = ref
        path = OUT / ("replay.sqlite" if args.replay else "inventory.sqlite" if args.inventory else "manifest.sqlite")
        if args.resume and not path.exists():
            raise RuntimeError("no manifest to resume")
        db = sqlite3.connect(":memory:" if args.replay else path, timeout=30)
        db.execute("pragma synchronous=FULL")
        if db.execute("pragma quick_check").fetchone() != ("ok",):
            raise RuntimeError("manifest integrity failure; inspect checkpoint before recovery")
        db.execute("create table if not exists metadata(key text primary key,value text)")
        db.execute("""create table if not exists routines(
            game text,address integer,size integer,callers text,callees text,hardware text,
            status text,reason text,cases integer default 0,thumb_sha256 text default '',
            timeouts integer default 0,primary key(game,address))""")
        if args.resume:
            if dict(db.execute("select * from metadata")) != metadata:
                old = dict(db.execute("select * from metadata"))
                if old.keys() == metadata.keys() and old["tools"] != metadata["tools"] and all(
                        old[k] == v for k, v in metadata.items() if k not in ("branch", "tools")):
                    with sqlite3.connect(OUT / f"stale-{time.time_ns()}.sqlite") as backup:
                        db.backup(backup)
                    return 78
                raise RuntimeError("inputs or tools changed; start fresh")
            git("rev-parse", "--verify", ref)
        else:
            if args.inventory:
                del metadata["branch"]
            elif not git("branch", "--list", ref.removeprefix("refs/heads/")):
                git("branch", ref.removeprefix("refs/heads/"), "HEAD")
            with db:
                db.execute("delete from metadata")
                db.execute("delete from routines")
                db.execute("drop table if exists jobs")
                db.execute("drop table if exists engineering")
                if db.execute("select 1 from sqlite_master where name='calls'").fetchone():
                    # Keep prior timestamps for rolling budgets, not per-job attempts.
                    db.execute("update calls set game=''")
                db.executemany("insert into metadata values(?,?)", metadata.items())
                for game, (_, rows, _) in plans.items():
                    db.executemany("insert into routines(game,address,size,callers,callees,hardware,status,reason)"
                                   " values(?,?,?,?,?,?,?,?)", [(game, *row) for row in rows])
        if args.engineering:
            unlocks = {}
            for group in blocker_ranking(db):
                match = re.match(r'\$([0-9A-F]{6})', group["blocker"])
                if match:
                    addr = int(match.group(1), 16)
                    unlocks[addr] = max(unlocks.get(addr, 0), group["routines"])
            engineering = Engineering(db, ref, images, candidates, worker_worktree, bounded, git, report, unlocks=unlocks)
            recipes = ROOT / "port/recipes.json"
            if recipes.exists():
                with db:
                    if args.replay:
                        db.execute("delete from recipes")
                    for key, obj in json.loads(recipes.read_text()).items():
                        if key in engineering.tasks:
                            answer = json.dumps(obj)
                            engineering.tasks[key][0].render(answer)
                            db.execute("insert or ignore into recipes values(?,?)", (key, answer))
        if args.inventory:
            report(db, "Inventory only (`build/routine-batch/inventory.sqlite`). No jobs dispatched. "
                   "Both titles passed two positive probes and rejected the broken third probe. "
                   "Local capacity and hang simulations passed. No model jobs started.",
                   status_path=OUT / "inventory-status.md")
            print(f"Inventory status: {OUT / 'inventory-status.md'} (STATUS.md unchanged)", flush=True)
            return
        if args.agents:
            checkpoint(db)
            workers.setup(db, worker_worktree)
            hold = OUT / "codex-not-before"
            if hold.exists():
                with db:
                    until = int(hold.read_text())
                    db.executemany("update models set until=max(until,?) where model=?",
                                   [(until, model) for model in workers.CODEX])
        if args.continuous:
            db.execute("create table if not exists watch_state(initial text)")
            if args.resume:
                row = db.execute("select initial from watch_state").fetchone()
                if row:
                    initial = row[0]
            with db:
                db.execute("delete from watch_state")
                db.execute("insert into watch_state values(?)", (initial,))
        refresh = (lambda force=False: refresh_if_changed(db, initial, force)) if args.continuous else None
        # Run both controls and one request per lane before long scalar sweeps.
        # Further work is multiplexed with the ordinary simplification queue.
        if engineering:
            engineering.replay()
            for _ in range(0 if args.replay else 8):
                if not engineering.turn()[0]:
                    break
            # An answer must reach verification before the full compiler
            # sweep, even when the eighth turn ended just after a response.
            engineering.settle_verification()
        for game, image in images.items():
            process(db, ref, game, image, plans[game][0], plans[game][2])
        routine_blocked = db.execute("select count(*) from routines where status='blocked'").fetchone()[0]
        if args.agents:
            failed = agent_dispatch(db, ref, images, plans, worker_worktree, bounded, probe, publish,
                                    git, report, engineering, refresh)
        else:
            failed = db.execute("select count(*) from routines where status='failed'").fetchone()[0]
        if engineering:
            engineering.refresh_once(refresh)
        if args.replay and not failed:
            stage = path.with_suffix(".tmp")
            stage.unlink(missing_ok=True)
            snapshot = sqlite3.connect(stage)
            try:
                db.backup(snapshot)
            finally:
                snapshot.close()
            stage.replace(path)
        if args.continuous:
            watch(db, initial, failed)
        report(db, f"Eligible queue finished; {failed} failed or blocked; "
               f"{routine_blocked} routines blocked by unverified dependencies. "
               "See `build/routine-batch/manifest.sqlite`.")
        return bool(failed)
    except (Exception, KeyboardInterrupt) as error:
        note = f"Stopped: {type(error).__name__}: {error}"
        try:
            report(db, note)
        except sqlite3.Error:
            report(None, note)
        if isinstance(error, KeyboardInterrupt):
            return 130
        if isinstance(error, (RuntimeError, ValueError, OSError, sqlite3.DatabaseError, subprocess.SubprocessError)):
            print(note, file=sys.stderr)
            return 2  # Never restart through a failed gate or storage error.
        raise


if __name__ == "__main__":
    raise SystemExit(main())
