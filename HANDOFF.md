# Handoff Tasks

**Status:** DONE
**Target Agent:** iceman

## Completed — sprite adapter inventory documentation (iceman)

Updated `docs/port-inventory.md` only (no code/Makefile/ledger/queue edits). Added `port/eb_sprite` as a native HAL adapter (not gameplay-bound) with the actual public signatures (`eb_sprite_mode_decode`, `eb_sprite_native_configure`, `eb_sprite_oam_record`), supported OBSEL size selectors 1/2 and GBA square OAM mapping, and the limited adapter/link-check scope. Cited `$C0:8D92` static callers (`$C0:8046`/`$C0:996B`, `$0062`) and runtime watch evidence (`$C0:8D95` -> `$7E:000E` `$61`, then `$C0:8D98` -> `$00:2101` `$61`; EBBR frame 61/VCount 238, EBGSB frame 60/VCount 235, DBR `$7E`/PBR `$C0`/M8/X16) from `docs/native-sprite-hardware.md`/`PROGRESS.md`. Explicitly did not infer a complete entry contract: runtime `$61` caller unidentified, static `$62` callers not runtime-confirmed, no flag-ledger row, no game call binding, no display comparison. Kept `$C0:B039` investigated but unsupported (static `$2130/$2131` writes, C2 call sites A=`$0000`/X=`$003F`; no helper writes observed in tested 2,000-frame reset route; no unused-register or GBA blending-equivalence claim).

Checks (all PASS): `export PATH="$PWD/build/usr/bin:$PATH" && set -o pipefail; make 2>&1 | tail -10`; `make -C port contracts`; `python3 -m unittest -v tools.port.test_eb_sprite` (5 tests); `python3 -m tools.port.check_sprite_source`; `python3 -m tools.port.check_sprite_link`; `git diff --check`. Source/link commands used existing local verified images and built menu ELFs.

## Prior Astra context (preserved)

## Astra continuation, 2026-12-30

The growth and tracked pipeline work below landed in `6c24213` and
`7b46bad`. Archive removals landed in `80c9156`. Only BPS patches are
intended for distribution, with the clean US SNES image as source.
Queue assignments are manual. Check the current slots and git log.
Preserve uncommitted queue and worker edits, local prototype and policy.

Current work is native descending transfers at $C0:8EED / $C0:8F15.
The compiler, save HAL, host and link probes are in the working tree.
First run `export PATH="$PWD/build/usr/bin:$PATH"`. Check for running
jobs and `build/astra-transfers-gate.log` before using build/native.
The gate is `make collection-dev-patch collection-hardware-test`.
Object runs add `C08EED C08F15` to the four required addresses below.
Isolated probes matched 64 copy and 68 fill cases for each title,
including descending byte-store order. The 8 KiB fill requires a longer
bounded host execution budget to reach the same return watch. No game
timing rule changed. Verify fresh links, both CLI Asar builds, and the
full suite before recording a milestone and committing only owned work.

## Main engineer continuity — 2026-12-30, outside cover during cooldown

`IDLE` means no `Finish your tasks.` worker assignment. The user has
asked an outside engineer to cover the **main engineer** role. Read
AGENTS.md, PROGRESS.md (especially the last three milestones), the
flag ledger, QUEUED.md, README.md and Makefile first. Do not take worker
tasks or modify routing. Three workers were running concurrently; check
their current slots and commits, not this snapshot. Preserve inherited
AGENTS.md, QUEUED.md, port/game.zip and port/games.zip deletions, untracked
collection/, staged changes and the unrelated downstairs stash. No push,
ROMs, zips, captures or generated files in commits.

**Priority:** reusable whole-program Asar/patched HiROM → native ARM7TDMI
compiler, not more hand-built scenes. No emulation or prerecorded playback
on cartridge. `snes-native` is single-image objects; `snes-to-gba` still
uses the paired development HAL. Neither is a complete game. Each patch
is its own reference. Keep automatic source/Thumb and real-link checks.

**Checkpoint:** `9af82f0` committed interprocedural widths, multiple RTL
exits, $C0:8FF7/$C0:9032 and live checks. `8c9a8f3` and `86b6a11` are
Iceman/DeepSeek work. Next milestone: incoming-D arguments, packed private
locals and native $C1:D08B stat growth. Its scoped files are README.md,
port/eb_party.c, tools/port/{check_field,check_live,collection_report,
compile_field,menu_probe,native_calls,native_leaf,recompile,routine_probe,
snes_to_gba,test_collection_report,test_native_calls}.py. Check git status
and recent log before editing: do not discard an uncommitted milestone.

**Resume in this order:**

1. `export PATH="$PWD/build/usr/bin:$PATH"; git status --short; git diff --stat; git diff --cached --stat; make`
2. A full `make collection-hardware-test collection-patch-check` was
   launched with output in `build/astra-growth-gate.log` (initial PID
   446830). Never run another job against build/native while it is live.
   Check completion and the first failure, if any. If interrupted, rerun
   that exact gate. Do not loosen comparisons or change frame schedules.
3. After green, exercise the changed CLI link for each patch separately:
   ```sh
   set -eo pipefail
   export PATH="$PWD/build/usr/bin:$PATH"
   for pair in 'ebbr:01 EBBR' 'ebgsb:02 EBGSB'; do
     rom="build/${pair#*:}.sfc"
     make snes-to-gba ASM="build/collection/${pair%%:*}/main.asm" ROM="$rom" REQUIRE='C08FF7 C09032 C1D08B C45F7B'
     dir="build/ports/earthbound-us-dc9bb451/$(sha256sum "$rom" | cut -d' ' -f1)"
     cmp "$dir/collection-dev/collection-dev.gba" hardware-test/TEBC-HT1.gba
     cmp "$dir/collection-dev/native.o" "$dir/objects/native.o"
   done
   ```
   The single-image objects were already regenerated for EBBR/EBGSB/US
   with this REQUIRE list: 57/926, 51/858, 49/835 direct targets and
   77,608/68,397/66,592 SNES9x comparisons. Isolated Thumb party ABI
   passed 4,730 per title. `make`, 63 targeted tests and 16 focused
   graph/report tests passed (overlapping suites).
4. If not already committed, record verified results in PROGRESS.md and
   ledger, run `make`, `make -C port contracts`, `git diff --check`,
   and commit only the scoped changes. $C1:D08B is M16/X16 DBR=$7E
   PBR=$C1, A=level, incoming D+$0E/$0F=rate/current. D shrinks by 19;
   odd local word +17, max nested depth 35. Full probes retain scratch,
   flags and caller bytes. Native specialization only publishes A and
   two RNG words, with a checked four-byte weight window. Require 164/80
   live calls on **each** cartridge. Early vitality/IQ bypass it in source.
5. Continue compiler work from `report.json` (`blocked_calls`, `issues`,
   `uncompiled_vectors`). Prioritize entrypoint reachability from reset
   $00:8141 → $C0:8000, NMI/IRQ, bounded memory transfers and HAL effect
   binding. Use tools/port/reset_contracts.py as evidence, not as a
   substitute for compilation. Do not claim a complete or release ROM.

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
