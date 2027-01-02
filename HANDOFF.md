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

## Main engineer continuation

At handoff, check whether the scheduler has integrated the 18 local
recipes after the 477-entry palette checkpoint. Private replay reached
509 isolated entries, 98/235 fixed cards and 332 dynamic gaps. See
PROGRESS.md. A running local verification can overlap the three free
models. Inspect each free model's separate log and the account cooldowns.
Let the scheduler select available routes and retain the 15% reserve.

1. Check `python3 -m tools.port.automation status` and `audit`. Use the
   **sibling** `../multi-snes-to-gba-automation/build/routine-batch/`
   for `lanes.log`, `contract-gaps.jsonl`, `routines.tsv` and
   `nested-cohort.jsonl`. Leave the fixed cohort and all SQLite state intact.
   Stop the scheduler and confirm exit before modifying tooling.
2. Re-rank direct dependencies. Private replay exposed `$C01EA2 -> $C01DED`
   (16 affected), `$C057AC -> $C054C9` (14) and `$C08841 -> $C087AB` (13).
   Check both patch ABIs and all dependencies of the enclosing callers
   in `tools/port/{engineering_rules,field_contracts,native_calls}.py`.
   Retain the accepted leaf recipes for `$C09C8F` and `$C09DA1`.
   `$C1196A ↔ $C186B1` and the `$C216DB/$C228F8/$C229BB` cycle still
   need bounded recursive contracts, not a dependency bypass.
3. Keep positive patched-source comparisons, rejected corrupt controls
   and per-title gains without losses. Run the checks in NEXT.md,
   `make collection-check` and a private offline replay with the accepted
   integration recipes. Update the ledger and PROGRESS.md only after checks.
   Require **235/235** and **zero dynamic nested gaps**, including mixed.
4. Merge tooling from main into local `auto/integration`, retaining its
   `port/recipes.json`. Only that file should differ. Synchronize the
   detached sibling at main. Push main only, then `doctor` and `resume`
   via `python3 -m tools.port.automation`. Never push generated probes or
   local backup refs. Historical log IDs may predate the identity rewrite.
