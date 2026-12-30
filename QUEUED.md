# The EarthBound Collection — manual worker queue

User trigger: **`Check QUEUED.md`**. Use it once with each named agent.
This queue is independent of `HANDOFF.md`. Work in any order. Run one
agent at a time in a shared checkout: `make` and the emulators use common
output paths. Do not start another worker yourself.

## Shared instructions

* Follow `AGENTS.md`'s queue workflow. Read the latest standalone link and
  fidelity milestones in `PROGRESS.md`, `README.md`, `Makefile`
  and `port/Makefile`. Run from the repo root, before edits:
  ```sh
  export PATH="$PWD/build/usr/bin:$PATH"
  set -eo pipefail
  git status --short
  git diff --stat
  git diff --cached --stat
  make 2>&1 | tail -30
  ```
* Only edit your listed files and **your own** status/result in this file.
  Preserve all inherited work, including dirty policy/progress files, archive
  deletions and untracked `collection/`. No ROMs, captures, generated headers,
  zips, agent config, build rules, unrelated refactors or pushes. Never stage
  everything. If a required local input or tool is absent, report the exact
  dependency, don't download or fabricate it. Never overwrite another run.
* Run your section's commands, then `make`, `make -C port contracts` and
  `git diff --check`. Re-read this file before updating your result. Record
  completed items, exact tests, measured results and open gaps. Stage explicit
  paths, selecting only your hunks in shared files. Inspect `git diff --cached`
  before committing; never include unrelated staged work. If isolation isn't
  possible leave your edits unstaged and report why. No speculative ledger
  entries. On two strikes revert only your broken hunks and record symbol,
  files, exact error and suspected cause here. On quota stop immediately
  with a resume note. Do not move on to another worker's section.

## Completed queue log (for Astra consolidation)

The five commits below, iceman's `874e7a1` and the Onett palette
follow-up are summarized in `PROGRESS.md`. No hardware runs or ledger edits.

- `cb606df` (**deepseek**): Extracted `eb_intro_set_flag` (`$C2:165E`,
  M=16 X=16 DBR=`$7E` PBR=`$C2`) in `port/eb_intro.{c,h}` and replaced
  prepare/start/loaded flag writes (11, 383, 469/11). Added 472-ID,
  `$0100`, zero-byte-success, null/out-of-range guard, and rejected
  alternate-map tests in `tools/port/hal_smoke.c`. Passed `make`,
  `contracts`, `menu-check`, `reset-thumb-check`, `menu-probe-check`.
  Open gap: native-only bounds guard; EBBR `$C2:165E` differs.
- `3f5f23f` (**flint**): Deduplicated Beginnings 30 text rows in
  `tools/port/intro_art.py` (17 unique rows, 14 shared blank rows;
  `intro_lines` + `intro_line_offsets`) and updated only the DMA source
  in `port/gba/eb_intro_video.c`. `menu-cart.bin`: 279,054 → 252,498 B;
  `menu-probe.bin`: 278,542 → 251,986 B (**26,556 B saved each**).
  All 29 Beginnings crops (835 one-step diffs), 24 Onett crops, launcher,
  choice and restart tests unchanged.
- `23ccb85` (**flint**): Packed `eb_font[2][6144]` (24,576 B) in
  `tools/port/menu_art.py` into `eb_font_pts[]` (2,483 halfwords:
  1,242 EBBR + 1,241 EBGSB, max 26/glyph) + `eb_font_offsets[2][97]`,
  and updated `glyph()` in `port/gba/eb_menu_probe.c`.
  `menu-cart.bin`: 252,498 → 233,290 B (**19,208 B saved**);
  `menu-probe.bin`: 251,986 → 232,790 B (**19,196 B saved**).
  Cumulative `flint` savings: **45,764 B** (`menu-cart.bin`) /
  **45,752 B** (`menu-probe.bin`). All visual, caption, launcher,
  choice and restart tests unchanged.
- `80eeaa6` (**iceman**): Added `docs/collection-intros.md` and the
  preview section in `README.md` (manual smoke checklist, viewport crop,
  BG/VRAM layout, source-to-native contracts, and unimplemented gaps).
- `f5522bd` (**iceman**): Created `docs/port-inventory.md` mapping the
  5 `port/eb_*.{c,h}` and 2 `port/gba/eb_*.c` modules (all `// SRC:`
  citations cross-checked verbatim against `docs/flag-ledger.tsv`, zero
  discrepancies) and refreshed `docs/collection-intros.md` for `cb606df`
  and `3f5f23f`.

## deepseek

**Status:** PENDING

**Goal:** Extract the guarded dequeue operation needed by later verified
events. Read `port/eb_intro.[ch]`, `tools/port/check_file_menu.py`
(`trace_foreground`), `docs/flag-ledger.tsv` and the `eb_intro_loaded`
tests in `tools/port/hal_smoke.c`. Edit only `port/eb_intro.[ch]`,
`tools/port/hal_smoke.c` and this slot.

1. Extract `uint32_t eb_queue_take(eb_event_queue_t *queue, uint16_t kind,
   uint32_t script)` from **the existing EBGSB cold path only**. `$C0:75DD`,
   M=16 X=16 DBR=$7E PBR=$C0. Keep `// SRC:` at the lifted work. Native
   guards: reject null, read >= 4, read == write, kind mismatch or script
   mismatch with no writes. On success set pending=0, current=kinds[read],
   read=(read+1)&3 and return 1. Do not clear slots, test pending, advance
   write or presume every map event follows this path. Preserve source flag
   commentary; helper success is a native status, not a new register claim.
2. In `eb_intro_loaded` preserve phase/flag-18 checks, invoke the helper
   with kind 8/script 0xc5e70b, then keep the original flag updates and
   continuation from the consumed slot. No struct, enum or ledger change.
3. Add ROM-free tests for all four read positions including wrap, full
   script bank mismatch, kind mismatch, empty, invalid read and null.
   Verify every unaffected field and all rejected queues byte-for-byte.
   Run `make`, `make -C port menu-check reset-thumb-check menu-probe-check`
   and shared gates. Report coverage and unchanged limits.

**Result:** —

## flint

**Status:** PENDING

**Goal:** Add the missing standalone **Beginnings** button-only path.
Edit only `tools/port/check_launcher_art.py` and this slot. Read
`tools/port/{fidelity,check_menu_probe,check_launcher_art}.py`,
`port/gba/eb_{launcher,menu_probe}.c`, `port/eb_file_menu.c`.
Host tests only, no CPU contracts or runtime edits.

1. Keep the existing EBGSB standalone test and report intact. Exercise
   Beginnings on the same standalone image via normal controls **before**
   swapping to EBGSB. Avoid another `gba_open` in the same process.
   Start on cartridge 0, confirm, verify the animated title against its
   six phase references, enter the first empty slot and default setup.
   Use Up/A/Start for the five Don't Care fields (0,1,2,3,5).
2. Reuse `Fidelity.check` and `picture`, synchronize exactly as `intro()`
   in `check_menu_probe.py` to Mode 0 DISPCNT=0x700. Check all 29 lines
   at the same timing offsets, only that roll allows one channel step.
   Assert whole SRAM unchanged between review and preview. Navigate B back
   through review and naming (see probe cancellation) to file menu, B to
   selector, release keys, then run the original 18-frame swap and EBGSB.
   No injected state, ROM patching, save edits or relaxed comparisons.
3. Run `make -C port launcher-art-check`, `make collection-check` and
   shared gates. Report both routes and JSON counts. Keep runtime and
   synthetic probe untouched. If the return route differs, record evidence
   rather than changing gameplay.

**Result:** —

## iceman

**Status:** PENDING

**Goal:** Document the new shared video HAL and authoring a scene test.
Edit only `docs/port-inventory.md`, `docs/collection-intros.md` and this
slot. Read `port/gba/eb_video.h`, the three `port/gba/eb_*.c` callers,
`tools/port/{menu_probe,fidelity,check_menu_probe,onett_art}.py` and
`tools/port/test_fidelity.py`.

1. Update inventory for immediate DMA3 widths, RAM-backed fill, zero
   guards, VBlank and shared scratch. Document the IWRAM glyph loop
   and exact Onett display transition gates; distinguish host vs hardware.
2. Add a concise example of tracing a route from the same state, relative
   ticks and segment inputs, replay and JSON diagnostics. Explain manifest
   dependencies and how to force fresh capture. Note that new scenes still
   need verified source behavior and native code. Reconcile stale numbers
   in the two assigned files only; don't presume other pending changes.
3. Check relative links and CLI names; run `python3 -m unittest
   tools.port.test_fidelity` and shared gates. No new acceptance claims.

**Result:** —

## Archived standalone rebase assignments (consolidated)

### Completed deepseek (`15faba1`)

**Status:** DONE

**Goal:** Make the event queue and walking API safe to extend with ROM-free
regressions. Edit only `tools/port/hal_smoke.c` and this result slot. Read
`port/eb_intro.[ch]` and existing Thumb coverage in `tools/port/check_reset_thumb.py`.

1. Exercise `$C0:64E3` (`M=X=16, DBR=$7E, PBR=$C0`) using a seeded queue.
   Assert suppression of the current kind changes nothing, repeated noncurrent
   kinds enqueue, four slots wrap and the fifth overwrites slot zero, pending
   becomes 1 and read/current stay untouched. Check all four script/kind pairs,
   including bank bytes, after each write. No new source lift.
2. Check all 16 D-pad masks with/without unrelated buttons against a literal
   direction table. Exercise all eight directions on a clear 64x64 ring with
   fractional starting coordinates; assert paired position changes against
   explicit expected offsets, including carry/borrow. Check invalid directions,
   null ring/position and blocked motion leave available position unchanged.
3. Run `make`, `make -C port menu-check reset-thumb-check` and shared gates.
   Report case counts; don't change implementation to fit a test.

**Result:** Added four ROM-free `hal_smoke.c` checks called from `main`; no
implementation, ledger, Makefile or media changes.

* `check_event_queue`: 9 `eb_queue_event` calls on a seeded queue. 2 current-kind
  suppressions (full 32-byte struct unchanged with distinct scripts); 2 repeated
  noncurrent enqueues into successive slots; 5 ring writes = 4 fill wrapping
  write back to 0 plus a distinct fifth pair overwriting slot 0, with all four
  script/kind pairs and bank byte (`script >> 16`) asserted after each write.
  Pending 0 -> 1, read/current/write and untouched pairs verified each step.
* `check_walk_direction`: 192 cases (16 D-pad masks x 12 patterns with unrelated
  buttons clear/set: 0, A/B/Select/Start combinations, L/R, 0xFF0F) against a
  literal 16-entry direction table.
* `check_walk_step_clear`: 64 `eb_walk_step` cases (8 fractional 16.16 start
  positions x 8 directions) on a clear 64x64 ring asserting paired X/Y offsets
  from literal tables, plus 4 explicit carry/borrow constants (east and NE
  carry, west and SW borrow) and 8 `eb_walk_to_door` paired cases with null door
  = 76 cases.
* `check_walk_guards`: 4 invalid directions x (step, door, X, Y) = 16 cases;
  4 null position/ring step/door calls; 3 null/non-direction collision calls
  preserving direction; 8 blocked-ring directions x (step, door) = 16 cases.
  Total 39 guard cases. All preserve available position/direction.
* Verification: `make` PASS (baseline `hal-smoke` + contracts + syntax +
  `py_compile`); `make -C port menu-check reset-thumb-check` PASS (including
  696 map decisions and all Thumb checks); `make -C port contracts` PASS;
  `git diff --check` PASS. Synthetic host checks only. No hardware run, no new
  source lift. Blocked test uses a uniform 0xc0 64x64 ring and a fractional
  position whose vertical retry does not clear flags; other collision geometry
  remains covered by `menu-check`/Thumb.

### Completed flint (`f1fa23f`)

**Status:** DONE

**Goal:** Guard the standalone build against accidental donor data or corrupt
source inputs. Edit only new `tools/port/test_collection_source.py` and this
slot. Read `tools/port/{collection_source,launcher_art,menu_probe}.py` and
`collection/prepare.py`. Host Python only; no register contracts.

1. Use standard `unittest`, temporary paths and mocks for module roots/environment.
   Test rejection of headered/wrong CRC US inputs, explicit missing EARTHBOUND,
   malformed patch header/checksum/source/target metadata, and wrong cached
   patched output. Use synthetic fixtures only; ensure earlier files remain
   unchanged if the second patch fails. No real build writes in unit tests.
2. Test selector cache truncation and same-size corruption with no donor present.
   Add a separate optional integration case using the existing verified local
   cache copied to temp without `inputs/`, checking slice lengths and combined
   CRC. Skip only that case when unavailable. Never commit fixture bytes.
3. Run `python3 -m unittest -v tools.port.test_collection_source`,
   `make -C port launcher-art-check` and shared gates. Report skips and gaps.

**Result:** New `tools/port/test_collection_source.py` (15 host unit tests,
standard `unittest`, temp roots via mocked module `ROOT`/environment, no
real build writes). Source input guards: wrong length, wrong CRC and
headered US source rejected (`expected clean, unheadered EarthBound (USA)`);
explicit missing `EARTHBOUND` surfaces the current `FileNotFoundError`.
Patch structure guards: wrong magic, wrong patch checksum, wrong source
metadata field and wrong target metadata/expected field all rejected as
`wrong US source or patch revision`; wrong cached patched output rejected
(`wrong patched image`). Second-patch failure test copies the verified
local `build/01 EBBR.sfc` + real first patch and a malformed second patch,
asserting the earlier output file is unchanged; skipped only if the
verified local cache is unavailable. Selector cache tests: truncated and
same-size corrupted cache rejected without a donor, missing cache without
donor raises `FileNotFoundError`, cache built from the verified donor,
and the optional verified local cache case checks slice lengths
(156, 2624, 2048, 32, 20512, 2048, 32; total 27452) and combined CRC
`0x80198ff0`. Verification: `python3 -m unittest -v
tools.port.test_collection_source` PASS (15 tests, 0 skips); `make -C
port launcher-art-check` PASS; `make` PASS; `make -C port contracts`
PASS; `git diff --check` PASS.

### Completed iceman (`7989098`)

**Status:** DONE

**Goal:** Bring current preview documentation in line with the independent
link. Edit only `docs/collection-intros.md`, `docs/collection-checklist.md`,
`docs/port-inventory.md` and your slot. Read latest PROGRESS, Makefiles,
`port/gba/eb_launcher.c`, `tools/port/{menu_probe,collection_source,launcher_art,check_launcher_art,check_menu_probe}.py`.

1. Update smoke steps for three timed cards, selector, direct titles and
   return path. Remove obsolete extra Start presses and overlay assumptions.
2. Map standalone CRT/linker, startup, art cache, selector preferences and
   test-only fixture image. Distinguish Mother 1+2 graphics import from a ROM
   base; document US source vs cached outputs and final BPS still outstanding.
3. Reconcile checklist evidence vs gaps, especially hardware, timing, audio
   and SRAM. Preserve historical evidence, no new pass claims. Check relative
   links, grep for stale current-tense donor instructions, run shared gates.

**Result:** Updated only `docs/collection-intros.md`, `docs/collection-checklist.md`, `docs/port-inventory.md`, and this slot (no code/Makefile/ledger/PROGRESS/media/routing edits). Intros now document the standalone flow: three automatic timed cards (no button advance), selector Up/Down swap + A/Start confirm, direct title then A/Start to file menu, and B return path (scene->party preview->review; file menu->selector). Removed the stale menu-probe "overlay over opening image" assumption and clarified `menu-probe.gba` as test-only fixture (synthetic in-memory SRAM/seed fixtures; restart carries only SRAM bus snapshot) vs standalone `menu-cart` cartridge. Mapped standalone CRT/linker/startup (`port/gba/crt0.s`, `port/gba/gba.ld`, `eb_launcher.c`), selector art cache (`selector-art.bin`, CRC32 `0x80198ff0` from Mother 1+2 graphics slices CRC32 `0x0a44569c` import only — not a ROM/runtime base), selector preference records (`MOTSEL128` x2 at SRAM `0x0e007f00`, outside both 8 KiB game partitions), and US source vs cached outputs (`collection_source.py`: clean unheadered US `DC9BB451` + `Patches070326.zip`; may reuse verified local patched outputs when source absent; writes outputs only when explicit source provided). Final BPS still outstanding / no donor-based release patch. Checklist reconciled with historical-evidence-only wording (menu-probe restart row marked prior due to dirty-tree rebase timing blocker noted in PROGRESS), explicit SRAM/timing/audio/hardware gaps, and preserved prior pass evidence. Relative-link check: no broken local links in the three docs. Stale-term grep: remaining `donor`/`overlay` mentions are warning/negative clarifications only (no current-tense donor instructions). Tests (repo root): `make` PASS (ROM-free baseline: contracts + hal-smoke + host link + GBA syntax checks + py_compile); `make -C port contracts` PASS; `git diff --check` PASS. Open gaps: no hardware/power-cycle/timing/audio/flash-cart validation; no new emulator pass claim; dirty standalone rebase `menu-probe-check` Onett timing blocker remains per PROGRESS (not rerun).

## Archived assignments (completed; do not rerun)

### Previous deepseek

**Status:** DONE

**Goal:** Make the verified event-flag write reusable for upcoming bedroom
events, and guard its current callers with ROM-free tests.

Read `port/eb_reset_contracts.h`, `tools/port/check_file_menu.py`,
`tools/port/check_reset_thumb.py` and local
`build/collection/ebgsb/bankC2.asm` `$C2:165E..16AC`. Edit only
`port/eb_intro.c`, `port/eb_intro.h`, `tools/port/hal_smoke.c` and your slot.

**Result:** Committed in `cb606df`. Extracted `eb_intro_set_flag` in
`port/eb_intro.c`/`.h` with the exact `$C2:165E` M=16 X=16 DBR=`$7E`
PBR=`$C2` SRC contract; replaced only prepare/start/loaded writes of
11, 383, and 469/11; added 472-ID, `$0100`, zero-byte-success,
null/out-of-range guard, and rejected alternate-map branch tests in
`tools/port/hal_smoke.c`. `make`, `contracts`, `git diff --check`,
`menu-check`, `reset-thumb-check`, and `menu-probe-check` passed.
No ABI size change; no ledger changes; no hardware run.

### Previous flint

**Status:** DONE

**Goal:** Replace the precomputed 16-level `onett_colors` table (8,192 B)
with the unpadded base palette (currently 140 entries, 280 B) and exact
per-frame integer scaling in `eb_intro_video.c`, without changing any
rendered pixels, cadence, or VRAM allocation.

Read `tools/port/onett_art.py` (`onett_header`), `port/gba/eb_intro_video.c`
(`brightness()` and `onett()`), and `tools/port/check_menu_probe.py`.
Edit only `tools/port/onett_art.py`, `port/gba/eb_intro_video.c`
(Onett brightness helper and line 206 call only), and your `## flint`
slot. This is build-time palette packing and a small native helper, not
a new 65816 lift. Do not alter `eb_intro_art.h`, `eb_menu_art.h`,
`onett_map`, `onett_tiles`, shared headers, `Makefile`, `port/Makefile`,
or `docs/flag-ledger.tsv`.

1. Record baseline `make -C port menu-cart menu-probe-check` and
   `wc -c build/native/menu-{cart,probe}.bin` (233,290 and 232,790 bytes
   after `23ccb85`). Currently `onett_colors` stores 16 × 256 `uint16_t`
   values (8,192 bytes) computed as
   `sum(((((c >> shift) & 31)*level)//15) << shift for shift in (0,5,10))`,
   even though only ~140 palette entries are used.
2. In `tools/port/onett_art.py`, emit `onett_colors` as the unpadded
   base `colors` list only (length `len(colors)`, do not hardcode 140).
   Assert `len(colors) <= 256` and every entry fits `uint16_t` (<= 0x7FFF),
   and assert in Python that scaling that base list over `level` 0..15
   (padded with zeros to 256 entries) matches the old 16 × 256 table
   exactly (0 mismatches across all 4,096 entries). Keep every other
   `onett_*` table unchanged.
3. In `port/gba/eb_intro_video.c`, add a static `onett_brightness(uint16_t level)`
   helper right next to `onett()` (or above it) and replace
   `copy16(0x05000000, onett_colors+256*level, 256);` with
   `onett_brightness(level);`:
   ```c
   static void onett_brightness(uint16_t level)
   {
       volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
       const uint16_t count = (uint16_t)(sizeof(onett_colors) / 2u);
       for (uint16_t i = 0; i < count; ++i) {
           uint32_t c = onett_colors[i];
           uint32_t r = ((c & 0x1fu) * level) / 15u;
           uint32_t g = (((c >> 5) & 0x1fu) * level) / 15u;
           uint32_t b = (((c >> 10) & 0x1fu) * level) / 15u;
           pal[i] = (uint16_t)(r | (g << 5) | (b << 10));
       }
       for (uint16_t i = count; i < 256u; ++i)
           pal[i] = 0;
   }
   ```
   Do not alter `brightness()` (Beginnings), `map_row()`, `caption()`,
   camera timing, or frame pacing.
4. Run `python3 -m py_compile tools/port/onett_art.py`, then
   `make -C port menu-cart menu-probe-check launcher-art-check`,
   `make`, `make -C port contracts`, and `git diff --check`. Repeat
   `wc -c build/native/menu-{cart,probe}.bin`. Acceptance: both binaries
   smaller by at least 7 KiB each (raw table savings 7,912 B), all 24
   Onett crops and the custom six-byte caption match with 0 new diffs,
   all 29 Beginnings crops (835 one-step diffs), launcher art check,
   both choices, and restart tests unchanged. Report before/after sizes,
   `len(onett_colors)`, and comparison results.

**Result:** Flint's base palette work finished and verified by Astra.
140 BGR555 colors (280 B). Exact reciprocal multiplication avoids Thumb
division; unchanged levels skip writes. The host checks all 4,096 values
and mGBA compares palette RAM at every level against the old table.
`menu-cart.bin` 233,290 → 225,466 B (7,824 saved); `menu-probe.bin`
232,790 → 224,958 B (7,832 saved). All step 4 commands passed including
the 24 Onett crops, custom caption, 29 Beginnings crops (835 one-step
differences), launcher, both choices and restarts. No hardware run.

### Previous iceman

**Status:** DONE

**Goal:** Add an EarthBound Collection acceptance/hardware checklist modeled
on upstream `docs/gba-hardware.md`, and cross-link `docs/port-inventory.md`
plus commit `23ccb85` in `docs/collection-intros.md`.

Read `AGENTS.md` (Acceptance + Runtime boundary), `docs/gba-hardware.md`,
`docs/collection-intros.md`, `docs/port-inventory.md`, and
`port/gba/eb_intro_video.c` (DMA fixed-source comment around line 139)
and `port/gba/eb_menu_probe.c` (Mode 4 VRAM comment around line 9).
Edit only new `docs/collection-checklist.md`, `docs/collection-intros.md`,
and your `## iceman` slot. Do NOT modify `docs/gba-hardware.md` (upstream
Mario doc), any C/Python/Makefile, `docs/flag-ledger.tsv`, `PROGRESS.md`,
or agent configs.

1. Create `docs/collection-checklist.md`: a concise, factual release and
   hardware acceptance checklist specifically for *The EarthBound Collection*
   (using `docs/gba-hardware.md` as structural inspiration, without copying
   Mario's test results as EarthBound results). Include status columns
   showing only what is actually verified (`host/mGBA PASS`, `DEV ONLY`,
   `NOT IMPLEMENTED`, or `NOT TESTED`) across:
   - **Six independent save slots** (3 EBBR + 3 EBGSB, paired records,
     copy/erase/setup/repair isolation, host Unicorn + mGBA restart vs
     untested real power cycles).
   - **Runtime boundary** (native ARM/Thumb AOT `port/eb_*.c` +
     `port/gba/eb_*.c`; no 65816/SPC700 interpreter/ROM loop in the
     native build; clearly note preview specializations vs lifted logic).
   - **Launcher & packaging** (English launcher, North American artwork,
     `build/native/The EarthBound Collection - File Menu.gba` dev image
     vs reserved `The EarthBound Collection.gba`).
   - **GBA hardware & timing checks** (Mode 4 halfword-only VRAM via
     EWRAM scratch, Game Pak fixed-source DMA ROM caveat from
     `eb_intro_video.c`, viewport crop `(8,32,248,192)`, `SRAM_V113`/byte
     SRAM, cartridge speed/interrupts/sound/timers/real GBA/flash carts).
   Link to `docs/collection-intros.md`, `docs/port-inventory.md`, and
   `docs/gba-hardware.md`. Do not claim hardware tests or gameplay pass.
2. Update `docs/collection-intros.md` minimally (preserve existing
   structure and wording):
   - Add a short link to `docs/port-inventory.md` for module-by-module
     exported functions and verified `// SRC:` ledger entries.
   - Note that `eb_font` in `build/native/eb_menu_art.h` is now packed
     into `eb_font_pts` (2,483 halfwords: 1,242 EBBR + 1,241 EBGSB) plus
     `eb_font_offsets[2][97]`, saving 19,208 B in `menu-cart.bin` and
     19,196 B in `menu-probe.bin` (commit `23ccb85`).
3. Run `test -s docs/collection-checklist.md`, `make -C port contracts`,
   `git diff --check`, and `make` (ROM-free baseline). Confirm zero
   changes to `docs/gba-hardware.md`, code, Makefiles, `docs/flag-ledger.tsv`,
   or `PROGRESS.md`.

**Result:** Added `docs/collection-checklist.md` (EarthBound-specific, modeled structurally on `docs/gba-hardware.md` without copying Mario test results). It includes status columns (`HOST PASS`, `mGBA PASS` development evidence only, `DEV ONLY`, `NOT IMPLEMENTED`, `NOT TESTED`) for six independent save slots (3 EBBR + 3 EBGSB paired records, copy/erase/setup/repair isolation, host/Thumb + mGBA restart evidence vs untested real power cycles), runtime boundary (native ARM/Thumb AOT `port/eb_*.c` + `port/gba/eb_*.c`, no 65816/SPC700 interpreter/ROM loop in native build; preview specializations vs lifted logic noted), launcher/packaging (dev `The EarthBound Collection - File Menu.gba` vs reserved `The EarthBound Collection.gba`), and GBA hardware/timing checks (Mode 4 halfword-only VRAM via EWRAM scratch per `eb_menu_probe.c`, Game Pak fixed-source DMA ROM caveat per `eb_intro_video.c`, viewport crop `(8,32,248,192)`, SRAM_V113/byte-SRAM/cart-speed/interrupts/sound/timers/real-GBA/flash-cart all marked untested/unimplemented as appropriate). Links to `docs/collection-intros.md`, `docs/port-inventory.md`, and `docs/gba-hardware.md`; no hardware/gameplay pass claims.

Updated `docs/collection-intros.md` minimally: added short link to `docs/port-inventory.md` for module-by-module exported functions and verified `// SRC:` ledger entries; added build-time note that `eb_font` in `build/native/eb_menu_art.h` is packed into `eb_font_pts` (2,483 halfwords: 1,242 EBBR + 1,241 EBGSB) plus `eb_font_offsets[2][97]`, saving 19,208 B in `menu-cart.bin` and 19,196 B in `menu-probe.bin` (commit `23ccb85`). Existing structure/wording preserved.

Tests: `test -s docs/collection-checklist.md` PASS; `make -C port contracts` PASS; `git diff --check` PASS; `make` PASS (ROM-free baseline). Confirmed zero changes to `docs/gba-hardware.md`, code, Makefiles, `docs/flag-ledger.tsv`, or `PROGRESS.md`.
