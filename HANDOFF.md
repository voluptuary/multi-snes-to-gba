# Handoff Tasks

**Status:** IDLE
**Target Agent:** astra

Standalone rebase resolved: caption drawing now fits the original schedule
at conservative Game Pak timing. No active manual handoff.

## Completed Tasks — upstairs documentation only (iceman)

Trigger: `Finish your tasks.` Read `AGENTS.md`, `PROGRESS.md` (especially
the last six milestones), `docs/flag-ledger.tsv`, this file, `README.md`,
`docs/collection-intros.md`, `docs/collection-checklist.md`,
`docs/port-inventory.md`, `tools/port/check_launcher_art.py` and
`tools/port/check_menu_probe.py`. Check `git status --short`, `git diff
--stat` and `set -o pipefail; make 2>&1 | tail -30` before edits.

1. Update stale statements in `docs/collection-checklist.md` and
   `docs/port-inventory.md` about titles, controls, collision and the
   post-intro stopping point. Distinguish EBBR's roll/party preview from
   EBGSB's playable bedroom and upstairs landing. Include the B exit,
   first lighting change and lit return. Other exits, field commands,
   general world/NPC logic, gameplay saves, audio and hardware validation
   remain gaps. Preserve the US EarthBound BPS-only release requirement.
2. Cite the actual verification split: `menu-check` 696 map decisions,
   `menu-probe-check` 18 scripted room + 18 walking + 8 door samples,
   `launcher-art-check` standalone button-only test (efc3eb7) four
   references and unchanged SRAM from review through return. Do not
   imply hardware, power-cycle or whole-game acceptance. No CPU lift or
   ledger edit. If cited, EBGSB $C0:449B, $C0:5B7B, $C0:7526 and
   $C0:6ACA are M=16 X=16 DBR=$7E PBR=$C0; $CF:0615/$CF:04DA are data.
3. Run `set -o pipefail; make 2>&1 | tail -30`, `make -C port contracts`
   and `git diff --check`. Report prior emulator results as Astra's
   evidence, not new runs. Append a short documentation note to
   `PROGRESS.md`, mark this handoff DONE with summary, and commit only
   these two docs, HANDOFF and your new progress hunk. Preserve inherited
   edits in PROGRESS and elsewhere. No queue, code, media or routing edits.

**Summary (iceman):** Updated `docs/collection-checklist.md` and `docs/port-inventory.md` to distinguish EBBR roll/party-preview-only from EBGSB's specialized playable bedroom/upstairs landing (D-pad from traced frame 3925, `B` exit to preview, first upstairs exit lighting change, lit return). Kept other exits/field commands/general world-NPC logic/gameplay saves/audio/hardware validation as gaps and preserved the US EarthBound BPS-only release requirement (clean US source, both input BPS CRC32 `DC9BB451`). Cited prior Astra evidence (not rerun): `menu-check` 696 map decisions; `menu-probe-check` 18 scripted room + 18 walking + 8 door samples; `launcher-art-check` standalone button-only test (`efc3eb7`) four references (`giygas-title-0.png`, `onett-ref-3950.png`, `door-ref-300.png`, `door-ref-444.png`) and unchanged SRAM from review through return. No CPU lift/ledger edit; no hardware/power-cycle/whole-game acceptance implied. Verification: `set -o pipefail; make 2>&1 | tail -30` PASS, `make -C port contracts` PASS, `git diff --check` PASS.

Everything below is historical; do not repeat the completed fixture task.

Foreground trace blocker resolved: the fast-speed flag clear crosses
VBlank. Native scene and queued-event transitions passed the host and
Thumb checks. Prior flint assignment below is done.

When Astra delegates self-contained work that is a better fit for a lighter agent (`deepseek`, `flint`, or `iceman`), Astra writes the full instructions below and stops to tell the user which agent to prompt with `Finish your tasks.`.

## Archived Tasks

Add the occupied-record recovery fixture queued in `PROGRESS.md`. Read
`AGENTS.md`, `PROGRESS.md`, `docs/flag-ledger.tsv`, `port/flag_contracts.h`,
`port/eb_reset_contracts.h`, `port/eb_save.h`, `port/eb_save.c`, `Makefile`
and `tools/port/hal_smoke.c`. Edit only `tools/port/hal_smoke.c` plus the
required progress and handoff notes. No new lift or contract changes.

1. Start with `git status --short`, `git diff --stat`, and `make` with
   pipefail. Preserve inherited changes, including the four unrelated
   additions to PROGRESS.md. Stage only your appended progress hunk.
2. In a separate synthetic test, initialize both 8 KiB partitions with
   `eb_save_startup` and distinct nonzero prefixes. Populate all three
   slots of each title, both copies identical within each pair. Use the
   existing blank records, setting only a unique nonzero byte 1..6 at
   record offset $4A (EBBR) or $51 (EBGSB). Set the little-endian sum at
   $1C to that byte and XOR at $1E to that byte shifted by 8 for EBGSB
   only. Assert all six pairs pass `eb_slot_payload_mask` and are occupied.
3. Snapshot all 16 KiB. For each title and slot independently flip a bit
   at payload offset $20 in the primary, backup, then both, restoring the
   snapshot before each case. On startup a single failure must restore
   the entire snapshot and report 0. Double failure must return exactly
   `1u << slot`, leave a blank pair with prefixes intact, and preserve
   every other byte. Check occupancy after each case. Do not change HAL
   code, existing fixtures, Makefiles, media, or routing.
4. Entry evidence: $EF:0B9E, $EF:0683, $EF:0825, $EF:07C0, $EF:0734,
   $EF:077B all M=16 X=16 DBR=$7E PBR=$EF. Strides $550/$500. Run
   `set -o pipefail; make 2>&1 | tail -n 30` and `make -C port contracts`.
   Mark DONE and commit only scoped work after green. No hardware claims.

## Last Completed Handoff

Added the occupied-record recovery fixture to `tools/port/hal_smoke.c` only (plus the appended `PROGRESS.md` note); no HAL, contract, ledger, Makefile, media or routing changes.

* `tools/port/hal_smoke.c`: both 8 KiB partitions are initialized with `eb_save_startup` and distinct nonzero prefixes; all three slots of each title get identical primary/backup copies whose unique occupied byte (record offset $4A for EBBR, $51 for EBGSB) and matching checksum words pass `eb_slot_payload_mask`, with all six pairs occupied and startup idempotent; a 16 KiB snapshot is restored before each case; case 0 damages the primary payload byte at +$20, case 1 the backup, case 2 both. A single failure restores the snapshot and reports 0; a double failure returns exactly `1u << slot`, leaves the affected pair blank with the prefix intact and every other byte preserved; occupancy is checked for all six pairs after each case.
* Entry evidence re-verified: $EF:0B9E, $EF:0683, $EF:0825, $EF:07C0, $EF:0734, $EF:077B all M=16 X=16 DBR=$7E PBR=$EF; strides $550 (EBBR) and $500 (EBGSB). `set -o pipefail; make 2>&1 | tail -n 30` and `make -C port contracts` passed.
