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

The previous 18-recipe batch is integrated. The last published recipe
checkpoint at takeover was 0a8e6706 (521 isolated pairs, 38 linked).
Check the 51 local recipes for terrain, actor lists, sprite creation,
arithmetic and register operations before starting another batch.
The scheduler can also assign five field branch cards. Let it select
available models. A free model can answer another request while its
previous card waits for verification. Check per-recipe logs for progress.
Check live five-hour usage independently of the scheduler's call counts.
At 15% remaining, finish the current task and refresh this handoff.

1. Check `python3 -m tools.port.automation status` and `audit`. Use the
   **sibling** `../multi-snes-to-gba-automation/build/routine-batch/`
   for `lanes.log`, `contract-gaps.jsonl`, `routines.tsv` and
   `nested-cohort.jsonl`. Leave the fixed cohort and all SQLite state intact.
   Stop the scheduler and confirm exit before modifying tooling.
2. Re-rank direct dependencies. Inspect the remaining callers of
   `$C01E49` and `$C08841 -> $C087AB`. Check both patch ABIs and all
   dependencies in `tools/port/{engineering_rules,spawn_contracts,cell_contracts}.py`.
   Sprite creation covers the first header for each of 17 shapes,
   IDs below 16, and the inhibited return. It does not prove live OBJ
   publication, a full queue retry, or arbitrary caller inputs.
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
