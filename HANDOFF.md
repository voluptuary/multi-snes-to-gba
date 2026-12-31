# Handoff Tasks

**Status:** IDLE
**Target Agent:** astra

## Assignment A continuation, 2026-12-31

The isolated object comparisons and hashes are in PROGRESS.md. No manual
worker slot was taken. The running scheduler owns its manifest. Recompute
discovery from each verified patch before using any batch totals.

Resume assignment A at the next dependency of $C0:B67F. After the
$C0:927C initialization loops it calls $C0:1A86 at $C0:B68B. Both
patches enter $C0:1A86 with REP #$31, LDX #0 and BRA to CPX #$0380
at $C0:1A95. The first comparison is M16 and later comparisons are M8
after SEP #$20. X stays 16-bit. Prove the first test separately and
the bounded INX back edge before accepting the byte fill. Check the
hidden B byte, final CPX flags, REP #$20 return and the entire write
span $7E:467E..$49FD including neighboring guards. Keep arbitrary
mixed-width joins rejected. Run the commands in PROGRESS.md plus
`--require C01A86` on each patch if newly supported.

* The first unresolved edge from 85 distinct EBBR entries ultimately reaches
  $F8:9A7C. Only constant callers $F8:9A55 and $F8:9A60 passed. $F8:9A2E
  now stops at the external D+$16 store at $F8:9A35. The $C3:E7E3 check
  against #$FFFF does not bound the other values. EBGSB has 39 blocked
  callers leading to $C3:E7F4, where ASL/TAX selects a whole word.
  Prove the producing stores and index domains separately for each patch.
* On both patches $C0:8756 starts with SEP #$20 (M8 or M16, X16).
  It calls $C0:8496, which calls $C0:841B. The first unresolved read is
  D+$7B at $C0:841D (24 distinct blocked callers per title). The path sets
  D and DBR to zero before JSR and polls $4212. It needs a real hardware
  binding and a DP contract outside the normal probe arena.
* The decoder was following an impossible fallthrough after BRA. On both
  patches $C0:74E1 and $C0:74F6 branch to $C0:7512 in M16. $C0:7510
  branches directly to $C0:7524 in M8. Reproduce all three paths with
  `python3 -m unittest tools.port.check_native_branches`. $C0:7477 still
  needs a bounded indirect read at $C0:74AA for scalar compilation. Its
  existing linked eb_map_object binding uses map_sectors in compile_field.py
  and check_objects in check_field.py. Preserve the M8 return and restrict
  callers to the converted 1,280 sectors.
* $C1:AD0A now passes on both patches. $C1:DC66 and $C1:DC1C reach
  $C1:86B1. The RTS at $C1:87E6 dispatches indirectly after PEA #$87E6
  and a pushed target minus one. Its continuation at $C1:87E7 jumps to
  $C1:8754. The outer PLD/RTL is at $C1:8B2A. Prove the handler set
  before following this dispatch. The foreground specialization in
  docs/collection-intros.md covers only selected scripts.

## Assignment B continuation

See `docs/native-sprite-hardware.md` for the corrected OBSEL contract.
Keep $C0:8D92 hardware-blocked until caller, tile resolution, publication
and linked display equivalence are proven. Do not reuse the original
branch's reversed size/base fields.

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
