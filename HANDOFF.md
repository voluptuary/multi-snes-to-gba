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

## Main engineer continuation — OpenCode Astra

Codex's 110-recipe batch is integrated, not pending. The deployed baseline
is 471/1,929 isolated entries, 92/235 fixed cards solved, 143 remaining,
and 327 dynamic nested-call gaps (zero mixed). This is not a linked gain.
The user requested the cleanup, push and checkout synchronization before
more blocker work. The scheduler is the only model-driven runner.

1. Check `python3 -m tools.port.automation status` and `audit`. Use the
   **sibling** `../multi-snes-to-gba-automation/build/routine-batch/`
   for `lanes.log`, `contract-gaps.jsonl`, `routines.tsv` and
   `nested-cohort.jsonl`. Leave the fixed cohort and all SQLite state intact.
   Stop the scheduler and confirm exit before modifying tooling.
2. Re-rank direct dependencies. The last audit exposed `$C4FBD7 -> $C0AC01`
   and the `$C01E0F` indirect read. Check the actual caller and both patch
   ABIs in `tools/port/{engineering_rules,window_calls,native_calls}.py`.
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
