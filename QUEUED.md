# The EarthBound Collection — manual worker queue

User trigger: **`Check QUEUED.md`**. Use it once with each named agent.
This queue is independent of `HANDOFF.md`. Work in any order. Run one
agent at a time in a shared checkout: `make` and the emulators use common
output paths. Do not start another worker yourself.

## Shared instructions

* Follow `AGENTS.md`'s queue workflow. Read the latest two intro milestones
  in `PROGRESS.md` (commits `95293a1` and `662d6c8`), `README.md`, `Makefile`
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

## deepseek

**Status:** DONE

**Goal:** Make the verified event-flag write reusable for upcoming bedroom
events, and guard its current callers with ROM-free tests.

Read `port/eb_reset_contracts.h`, `tools/port/check_file_menu.py`,
`tools/port/check_reset_thumb.py` and local
`build/collection/ebgsb/bankC2.asm` `$C2:165E..16AC`. Edit only
`port/eb_intro.c`, `port/eb_intro.h`, `tools/port/hal_smoke.c` and your slot.

1. Extract `uint32_t eb_intro_set_flag(eb_intro_t *intro, uint16_t id,
   uint16_t value)` using the existing `eb_intro_flag` ledger contract:
   `$C2:165E`, M=16 X=16 DBR=$7E PBR=$C2. Preserve the exact SRC comment.
   A=id, X=value. DEC makes the ID zero-based; three LSRs select byte;
   `$C4:562F` masks are 01,02,04,08,10,20,40,80. SEP #$20 narrows only A.
   LDY/BEQ on the full 16-bit value selects clear (EOR #$FF then AND)
   or set (ORA); write one byte. REP #$20 and AND #$00FF leave the
   updated byte in A. Document flag effects; don't expose CPU state.
   Native wrapper returns **1 on success**, even when the byte becomes
   zero, 0 on null or ID outside 1..`sizeof(intro->flags)*8` (currently
   472). Bounds are a native safety guard, not an inferred SNES branch.
2. Replace only existing writes of 11, 383 and 469 in prepare/start/loaded
   with this helper. Keep cold zeroing, flag 18 alternate-branch rejection,
   queue order, record layout and all phase behavior unchanged. No new
   opcode handling or expansion of the flag buffer.
3. In `hal_smoke.c`, test every valid ID on patterned bytes for clear, set,
   idempotent repeats and nonzero `$0100`; compare the entire initialized
   struct against an independent expected copy after each write. Include
   null, 0, 473, `$FFFF` and neighbor-byte preservation. Test that a
   rejected alternate map branch leaves the full prepared state unchanged.

Run `make && make -C port menu-check reset-thumb-check menu-probe-check`.
Acceptance: all green, no ABI size change, unchanged scene comparisons
and no premature save. Report which source behavior the tests establish.

**Result:** Extracted `eb_intro_set_flag` in `port/eb_intro.c`/`.h` with the exact `$C2:165E` M=16 X=16 DBR=$7E PBR=$C2 SRC contract: one-based ID maps to byte `(id-1)>>3` and `$C4:562F` mask `(id-1)&7`; the full 16-bit value selects clear (`0`) versus set (any nonzero, including `$0100`); one byte is written and success is 1 even when it becomes zero. Native guard returns 0 for null or IDs outside 1..472. Replaced only the prepare flag 11, start flag 383, and loaded flags 469/11 writes; cold zeroing, flag-18 rejection, queue order, record layout and phases are unchanged. `hal_smoke.c` tests all 472 IDs on patterned bytes for clear, set, idempotent repeats and `$0100`, comparing the whole initialized struct after every write (also proving neighbor-byte preservation), zero-byte success, null/0/473/`$FFFF` rejection without writes, and a rejected alternate-map branch leaving the full prepared state unchanged.

Tests: `make`, `make -C port contracts`, `git diff --check` passed. `make -C port menu-check reset-thumb-check menu-probe-check` passed: both reset/file-menu traces, all Thumb party/intro/save/menu checks, Beginnings 29 crops with 835 one-step differences (unchanged), Onett 24 crops and custom six-byte caption matched, both-choice restart/exit and unchanged-SRAM checks. No struct/ABI size change; no ledger changes. Open gaps: no hardware run; the lifted write targets the queued EBGSB `$C2:165E` contract, and its bounds guard is native-only (EBBR `$C2:165E` differs).

## flint

**Status:** DONE

**Previous completed:** `3f5f23f` — deduplicated Beginnings intro text rows (17 unique rows, 26,556 bytes saved per binary).

**Goal:** Pack the file-menu glyph point table (`eb_font`) in
`build/native/eb_menu_art.h` without changing any rendered pixels,
widths, clipping, or VRAM/EWRAM usage.

Read `tools/port/menu_art.py`, `port/gba/eb_menu_probe.c` (`glyph()`),
and `tools/port/check_menu_probe.py`. Edit only `tools/port/menu_art.py`,
`port/gba/eb_menu_probe.c` (`glyph()` only), and your `## flint` slot.
This is build-time data packing and a 3-line native lookup change, not
a new 65816 lift. Do not alter `eb_intro_art.h`, `eb_onett.h`, shared
headers, `Makefile`, `port/Makefile`, or `docs/flag-ledger.tsv`.

1. Record baseline `make -C port menu-cart menu-probe-check` and
   `wc -c build/native/menu-{cart,probe}.bin` (252,498 and 251,986 bytes
   after `3f5f23f`). Currently `eb_font[2][6144]` pads every glyph to 64
   `uint16_t` words (24,576 bytes total; measured non-padding usage is
   1,242 points for EBBR and 1,241 points for EBGSB, max 26 per glyph).
2. In `tools/port/menu_art.py`, replace `eb_font[2][6144]` with:
   - `static const uint16_t eb_font_pts[]` — flat packed pixel-offset
     pool (game 0 glyphs 0..95, then game 1 glyphs 0..95, exact same
     `240*y + x` offsets in the exact same order).
   - `static const uint16_t eb_font_offsets[2][97]` — per-game monotonic
     start/end indices into `eb_font_pts` so glyph `i` of game `g` spans
     `[eb_font_offsets[g][i], eb_font_offsets[g][i+1])`.
   Keep `eb_names`, `eb_widths`, `eb_styles`, `eb_borders`, `eb_sprites`,
   and `eb_palette` unchanged. Keep the `< 64` points check, assert all
   offsets fit `uint16_t`, are monotonically non-decreasing, and end at
   `len(eb_font_pts)`, and reconstruct every glyph's point list in Python
   to assert exact equality with the pre-pack per-glyph lists. Do not
   hardcode the point counts (1,242 / 1,241) or game totals.
3. In `port/gba/eb_menu_probe.c` (`glyph()` only), replace the
   `eb_font[v->game]` lookup with:
   ```c
   const uint16_t *off = eb_font_offsets[v->game];
   for (uint16_t i = off[c-32]; i < off[c-31]; ++i)
       dst[eb_font_pts[i]] = color;
   ```
   Keep the `c < 32 || c > 127` fallback, `x <= 232 && y <= 144` clip,
   color, and `eb_widths` return untouched.
4. Run `python3 -m py_compile tools/port/menu_art.py`, then
   `make -C port menu-cart menu-probe-check launcher-art-check`,
   `make`, `make -C port contracts`, and `git diff --check`. Repeat
   `wc -c build/native/menu-{cart,probe}.bin`. Acceptance: both binaries
   smaller by at least 16 KiB each (expected ~19,222 bytes), all 29
   Beginnings crops (835 one-step diffs), all 24 Onett crops, custom
   six-byte caption, launcher art check, both choices, and restart tests
   unchanged. Report before/after sizes, packed point counts, and results.

**Result:** Packed the file-menu glyph point table without changing any
rendered pixel, width, clip or VRAM/EWRAM usage. `tools/port/menu_art.py`
now builds a flat `eb_font_pts` pool (2,483 halfword offsets: 1,242 for
EBBR and 1,241 for EBGSB, max 26 per glyph) plus `eb_font_offsets[2][97]`
with absolute start/end indices into that pool; per-glyph point lists
are reconstructed and asserted byte-exact against the pre-pack lists,
offsets are checked for uint16 range, monotonicity and pool coverage,
and the `< 64` points check is kept. `port/gba/eb_menu_probe.c`
(`glyph()` only) now uses the `eb_font_offsets[v->game]` span and
`eb_font_pts[i]`, with the clip, fallback and `eb_widths` return
unchanged. Baseline `make -C port menu-cart menu-probe-check`:
menu-cart.bin 252,498 bytes, menu-probe.bin 251,986 bytes. After:
233,290 and 232,790 bytes (19,208 and 19,196 saved, at least 16 KiB
each). `python3 -m py_compile tools/port/menu_art.py`, `make -C
port menu-cart menu-probe-check launcher-art-check`, `make`,
`make -C port contracts` and `git diff --check` passed; Beginnings 29
crops with 835 one-step differences (baseline unchanged), Onett 24
crops matched, custom six-byte caption matched, launcher art check
and both choices/restart tests unchanged. Open gaps: no hardware run.

## iceman

**Status:** PENDING

**Goal:** Document the actual cartridge experience and precise next
handoffs so testers and future lifters don't mistake previews for gameplay.

Read `port/eb_intro.{c,h}`, `port/gba/eb_intro_video.c`,
`port/gba/eb_menu_probe.c`, `tools/port/{intro_art,onett_art,menu_probe,
check_menu_probe,check_file_menu}.py` and `docs/flag-ledger.tsv`. Edit
only `README.md`, new `docs/collection-intros.md`, and your slot. No code,
generated assembly, progress-history rewrites or ledger edits.

1. Add a concise collection development section near the launcher artwork
   in `README.md`, linked to the new guide. Distinguish local opening input
   from `build/native/The EarthBound Collection - File Menu.gba`, and that
   development image from the reserved release name. List verified build
   commands, existing local prerequisites and both preview filenames.
   Do not modify Mario instructions or suggest distributing ROMs.
2. In the guide provide a manual smoke checklist for both choices, empty
   slot → setup → naming (Up, A for Don't Care; repeated A cycles; Start
   accepts) → review → intro → preview → B. Explain settings writes versus
   RAM-only names, scene B exit versus preview B, and what is not saved.
   Include the viewport crop, native BG/VRAM layout and per-title test
   coverage. Distinguish the default-name caption test from custom names.
3. Add a source-to-native table: `$C1:86B1` M16/X16 and nested EBBR
   M16/X8, DBR=$7E PBR=$C1; `$C4:9D6A`, `$C4:9D1E` M16/X16 DBR=$7E
   PBR=$C4; `$C0:75DD` M16/X16 DBR=$7E PBR=$C0; `$C2:165E` M16/X16
   DBR=$7E PBR=$C2. Separate script/data addresses from CPU contracts.
   Note EBBR `$F3:FED3`/`$F3:FEC3` continuations, map reload gap, and
   EBGSB's `$C5:E711` state versus specialized flyover display. Explicitly
   identify the unimplemented bedroom, controls, audio and hardware checks.
   Do not claim the queued script has executed past the verified state.

Run `make -C port contracts`, `git diff --check`, and
`test -s docs/collection-intros.md && grep -F 'docs/collection-intros.md' README.md`.
Cross-check all listed targets against the makefiles and paths against
the actual scripts; no cartridge rebuild required. Report any discrepancy
instead of guessing at behavior or editing source code.

**Result:** —
