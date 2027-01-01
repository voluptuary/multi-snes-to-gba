# Manual handoff

Purpose: hold one active, scoped manual assignment for a named worker.

**Status:** IDLE
**Target Agent:** astra

No worker assignment is pending. Resume notes and verified results belong in
`PROGRESS.md`; recurring batch operation belongs in
[`docs/routine-batch.md`](docs/routine-batch.md).

When an assignment is active, replace this note with its target, exact files,
verified source contracts, acceptance criteria, and commands. Clear it to
IDLE when the assignment is complete. Engineering A and B remain open in
[the assignment guide](docs/codex-blockers.md). See [NEXT.md](NEXT.md) for the current step.

## Main engineer continuation — Codex account

User is switching accounts, **not** requesting a manual worker dispatch.
Continue in this same main checkout. Read AGENTS.md, NEXT.md, PROGRESS.md,
docs/flag-ledger.tsv and docs/routine-batch.md first. Goal: **zero unsupported
nested-call blockers on both patches**. Do not count disappearance from the
ranking as a fix. Require all 235 fixed cohort cards fully verified and no
dynamic nested-call gaps, including mixed causes. The scheduler's “eligible
queue finished” is not that goal.

### At transfer

- Local main code checkpoint `b8a60746`, not deployed. `origin/main` and
  detached `../multi-snes-to-gba-automation` at `2282cbd6`; local
  `auto/integration` at `d643dfab` retains the accepted recipes. Scheduler
  stopped. Preserve its `build/routine-batch/` databases, reservations,
  `nested-cohort.jsonl`, accepted probes and recipes. No second runner,
  direct SQLite edits, quota overrides, new credentials or routing changes.
- Deployed: 305 isolated entries, 39/235 solved. Latest completed offline
  replay **before** record open/clear: 445 entries, 86/235 solved, 149 left;
  305 dynamic nested cards plus one mixed. 90 recipes, 140 gains, no losses,
  321,120 comparisons. **Not linked gameplay.** See `build/combined-results`,
  `build/combined-replay.log` and `build/combined-gaps.jsonl`. Its initial
  audit describes the old inventory; use the post-replay audit. No job running.
- `tools/port/record_open.py` and `engineering_rules.py` now cover $C104EE and
  $C10F40. Both patches passed 880 and 528 isolated comparisons respectively
  with controls (`build/record-check.log`). These four pairs still need the
  full dependency sweep. `make`, contracts, reset rebuilds, 337 tests passed;
  the previous cartridge run predates these two rules. Add record regressions
  in `tools/port/test_native_calls.py` for a bad helper digest, failed bounds,
  cycle rejection without partial mutation, and full-pool vs bypass returns.

### Run next, from main

```sh
git status -sb; git diff --stat; git diff --cached --stat; git worktree list
export PATH="$PWD/build/usr/bin:$PATH" LD_LIBRARY_PATH="$PWD/build/usr/lib/$(cc -dumpmachine)"
PYTHONPATH=. python3 build/checkmore.py c104ee c10f40
PYTHONPATH=. python3 build/replay-save.py >build/record-results 2>&1
```

These are local ignored helpers in this checkout, not worker services.
`build/replay-save.py` now copies tooling differences against `auto/integration`
even after main commits. It uses a private temporary checkout and writes
`build/replay-save.log` and `build/save-gaps.jsonl`. Inspect the exit status,
both logs, per-recipe gains, negative controls, old minus new (must be empty),
`Original solved` and final audit. If a prerequisite is missing, fix it;
do not relax `check_local_gains`, remove the parent or count a plan as evidence.
`PYTHONPATH=. python3 build/cohort-check.py` is a candidate-only diagnostic.
Use `build/bothread.py` and `build/cf.py` with bare hex addresses to inspect
the next blockers. Re-rank after replay; likely targets include $C186B1,
$C1004E, $C12DD5, $C0ABE0, $C1196A and $C4FBBD. Keep all changes native AOT.

```sh
make && make -C port contracts && python3 -m tools.port.reset_contracts
python3 -m unittest discover -s tools/port -t . -p 'test_*.py'
make collection-check
git diff --check
```

After passing, update evidence, clear this continuation section, explicitly
stage/review and commit. With automation still stopped and both trees clean,
merge main **into** `auto/integration` via a temporary Git worktree, not the
reverse. Verify the integration recipe blob is unchanged from before the merge
and the only tree difference vs main is `port/recipes.json`. Remove the
temporary worktree. Never push integration or generated data. Then:

```sh
git -C ../multi-snes-to-gba-automation switch --detach "$(git rev-parse main)"
python3 -m tools.port.automation doctor
git push origin main
python3 -m tools.port.automation resume
python3 -m tools.port.automation status
```

Confirm local integration in the sibling's `build/routine-batch/lanes.log`
and `local.log`, not just tmux startup. Check the actual post-integration
audit. Stop via `python3 -m tools.port.automation stop` and wait for exit
before the next compiler changes. Continue until both zero-blocker checks
pass; do not publish unsupported contracts as verified.
