# The EarthBound Collection — manual worker queue

User trigger: **`Check QUEUED.md`**. One named agent per run. Independent of `HANDOFF.md`.
Work in any order. Shared checkout: run one agent at a time (`make`/emulators use common outputs).

## Shared instructions

* Follow `AGENTS.md` queue workflow. Read latest standalone and independent fidelity milestones in `PROGRESS.md`, `README.md`, `Makefile`, `port/Makefile`. Before edits, from repo root:
  ```sh
  export PATH="$PWD/build/usr/bin:$PATH"
  set -eo pipefail
  git status --short
  git diff --stat
  git diff --cached --stat
  make 2>&1 | tail -30
  ```
* Edit only your listed files and **your own** status/result here. Preserve inherited work (dirty policy/progress files, archive deletions, untracked `collection/`). No ROMs/captures/generated headers/zips/agent config/build rules/unrelated refactors/pushes. Never stage everything. Missing local input/tool: report exact dependency, don't download/fabricate. Never overwrite another run.
* Run section commands, then `make`, `make -C port contracts`, `git diff --check`. Re-read this file before updating your result. Record completed items, exact tests, measured results, open gaps. Stage explicit paths (select only your hunks in shared files); inspect `git diff --cached` before commit. If isolation isn't possible leave edits unstaged and report why. No speculative ledger entries. Two strikes: revert only your broken hunks, record symbol/files/exact error/suspected cause here. Quota: stop immediately with resume note. Do not take another worker's section.

## Commit history (compact)

- `cb606df` deepseek: extracted `eb_intro_set_flag` (`$C2:165E` M16/X16 DBR=$7E PBR=$C2) in `port/eb_intro.{c,h}`; hal_smoke guards. `make`/contracts/menu-check/reset-thumb-check/menu-probe-check PASS.
- `3f5f23f` flint: deduped Beginnings intro rows (`intro_lines`+offsets); `menu-cart.bin` 279054->252498 B, `menu-probe.bin` 278542->251986 B (-26556 each). Visual/launcher/choice/restart checks unchanged.
- `23ccb85` flint: packed `eb_font[2][6144]` into `eb_font_pts`+offsets; `menu-cart.bin` 252498->233290 B, `menu-probe.bin` 251986->232790 B (-19208/-19196). Cumulative flint savings -45764/-45752 B.
- `80eeaa6` iceman: added `docs/collection-intros.md` + README preview section.
- `f5522bd` iceman: added `docs/port-inventory.md`; refreshed intros for `cb606df`/`3f5f23f`.
- `7989098` iceman: aligned preview docs with standalone launcher flow (timed cards/selector/direct title/return path; CRT/linker/art cache/preferences/US source-vs-cache/BPS outstanding; probe fixture clarified). `make`/contracts/`git diff --check` PASS.

No hardware runs or ledger edits from these queue items.

## deepseek

**Status:** DONE

**Goal:** Exercise the signed DEY loop boundary in new
`tools/port/test_transfer_limits.py` only, plus this slot. Read
`native_transfer.py` and `test_native_transfer.py` under tools/port.
Use synthetic relocated code, generated C from `lower_transfer`, strict
host cc and ctypes, no game images or shared outputs. For both copy
and fill cover counts 0, 1, $7FFF, $8000, $8001 and $FFFF. DEY tests
bit 15 of the decremented Y before the body. Exactly $8000 writes
32768 bytes, larger counts write none. Check packed Y:A including
the copy's preserved high byte, untouched guards and source bytes.
Include overlapping copy in both directions and derive expected
bytes by a descending reference loop. Run
`python3 -m unittest -v tools.port.test_transfer_limits` and shared
checks. No production or ledger edits.

**Result:** `tools/port/test_transfer_limits.py` only (plus this slot). Synthetic relocated copy/fill loops at `$C0:0800`/`$C0:0900` in a 64 KiB HiROM image with relocated pointer operands (`$44`/`$3A` copy, `$2E` fill), lowered through `lower_transfer(...).emit()`, compiled with strict `cc -std=c11 -Wall -Wextra -Werror -fPIC -shared` and run via ctypes (no game bytes). Copy matrix: 6 counts (`0`, `1`, `$7FFF`, `$8000`, `$8001`, `$FFFF`) on a 32768-byte guarded destination and patterned source; expects descending reference loop output and packed Y:A, including the copy's preserved high byte and final loaded low byte (`src[0]` only when the body runs), exact 32768 changed bytes at `$8000`, zero changed bytes at `$8001`/`$FFFF`, untouched 64-byte guards, and unchanged source bytes. Fill matrix: 6 counts x 4 incoming A words (`$0000`, `$1234`, `$BEEF`, `$FFFF`) = 24 cases; expects packed Y:A with A unchanged, exact write counts, and guards. Overlap copy: both directions (`dst_before_src`, `src_before_dst`) x 2 offsets (1, 64) x 6 counts = 24 cases over a shared buffer; full memory derived by descending reference loop, guards and non-overlapping source tails/prefixes unchanged. Total 54 calls. PASS: `python3 -m unittest -v tools.port.test_transfer_limits` (3 tests, 0.325s), `make`, `make -C port contracts`, `git diff --check`. Limitations: synthetic host-only compiler/C coverage; no game images, production/ledger edits, cartridge, emulator, hardware or gameplay claims.

### Archived rotate flag tests

**Archived status:** DONE (`8b64c7b`)

**Goal:** Add ROM-free tests in new `tools/port/test_shift_flags.py`
and this slot only. Read `native_leaf.py`, `native_calls.py` and
`test_native_calls.py` under tools/port. Use a synthetic bare M16/X16
DBR=$7E PBR=$C0 RTL routine and strict host cc/ctypes. Exercise ROL and
ROR in accumulator and absolute scalar ($2000) forms, all 16 incoming
N/V/Z/C combinations, at least eight words including 0, 1, $7FFF,
$8000, $FFFF, and distinct X/Y and output guards. Derive the outgoing
carry, N/Z and retained V independently. Confirm the scalar form leaves
A unchanged. Reject a byte-width memory rotate if unsupported, with no
production edits. Run `python3 -m unittest -v tools.port.test_shift_flags`
and shared checks. Report cases and limits.

**Result:** `tools/port/test_shift_flags.py` only (plus this slot). Synthetic 64 KiB HiROM image with explicit `$C0:0100` JSL root and bare M16/X16 DBR=$7E PBR=$C0 RTL routine at `$C0:0110`, compiled through `CallGraph`/`plan` with strict host `cc -std=c11 -Wall -Wextra -Werror -fPIC -shared` and ctypes (no game bytes). Accumulator forms `ROL A` (`2a 6b`) and `ROR A` (`6a 6b`), reported `words=[]`; absolute scalar forms `ROL $2000` (`2e 00 20 6b`) and `ROR $2000` (`6e 00 20 6b`), reported `words=["$7E:2000"]`, `caller_words=[]`, `max_dp_bytes=0`. Matrix: 2 ops x 2 forms x 10 words (`0`, `1`, `2`, `$4000`, `$7FFF`, `$8000`, `$8001`, `$C000`, `$AA55`, `$FFFF`) x 2 distinct X/Y pairs x all 16 incoming N/V/Z/C = 640 cases per form, 1,280 total. Independent oracle derives rotated word and outgoing carry; expected flags are outgoing C at bit 0, retained incoming V at bit 6, N from result bit 15 and Z from result == 0. Checks return A (rotated for accumulator; unchanged incoming A `$A5C3` for scalar), X/Y, full status word, scalar `$2000` result at out[3], and `GUARD_BEFORE=$A55A`/`GUARD_AFTER=$5AA5` sentinels bracket every out[] buffer; accumulator also checks the next word beyond out[2] remains `$DEAD`. Byte-width memory rotates (`SEP #$20; ROL/ROR $2000; REP #$20; RTL`) rejected for both ops via `UnsupportedLeaf` "unsupported M8 operation"; node blocked, not compiled. PASS: `python3 -m unittest -v tools.port.test_shift_flags` (3 tests, 0.271s), `make`, `make -C port contracts`, `git diff --check`. Limitations: synthetic host-only compiler/C coverage; no production, ledger, cartridge, emulator, hardware or gameplay claims. `QUEUED.md` edit left unstaged because the inherited uncommitted rewrite mixes all worker sections and this slot's hunk cannot be isolated against HEAD; test module committed separately.

### Archived caller argument tests

**Archived status:** DONE

**Goal:** Exercise multiple caller words and nested packed frames in a
new `tools/port/test_dp_arguments.py` only, plus this slot. Read
`tools/port/{native_calls,native_leaf,test_native_calls,test_call_abi}.py`.
Use synthetic M16/X16 binary DBR=$7E PBR=$C0 routines and strict host cc.

1. In a private-frame child read incoming D+$00 and D+$0E in reverse
   order with one absolute scalar. Check the reported layout, result,
   X/Y, PLD flags, unchanged input words and canaries for at least
   three safe direct pages and boundary data including $0000 and $FFFF.
2. Call the child by JSL from a parent that initializes both words.
   Verify the parent exposes only its scalar and keeps both locals
   across the call. Reject a parent initializing only one word, a
   branch bypassing one initialization, and a child reading D+$10.
   Use the existing host fixture pattern, no ROMs or production edits.
   Run `python3 -m unittest -v tools.port.test_dp_arguments` and shared
   checks. Report measured cases and any unsupported forms.

**Result:** `tools/port/test_dp_arguments.py` only (plus this slot). Synthetic 64 KiB images with an explicit `$C0:0100` JSL root; strict host `cc -std=c11 -Wall -Wextra -Werror -fPIC -shared` and ctypes (no game bytes). Child `$C0:0110`/`$C0:0150` is a 2-byte PHA private-frame M16/X16 routine that reads incoming D+$0E first (DP `$10`) then D+$00 (DP `$02`), computes caller D+$00 - caller D+$0E with `SEC; SBC`, stores the result to the single absolute scalar `$2000`, sets X=`$1234`/Y=`$5678`, then PLD/RTL. Reported layout: child `words=["$7E:2000"]`, `caller_words=["D+$00","D+$0E"]`, `max_dp_bytes=2`, `caller_dp=[0,14]`. Standalone matrix: 3 safe D pages (`$0180/$1D00/$1FE0`) x 5 low words x 5 high words (`$0000/$0001/$7FFF/$8000/$FFFF`) = 75 cases; checks return A and scalar result, X/Y, PLD C/V with N/Z clear, both caller words unchanged in `out[]`, and guards before/after. Parent `$C0:0110` is a 16-byte PHA private frame storing A at `$00` and X at `$0E`, JSL `$C0:0150`, then reuses both locals with `LDA $0E; SEC; SBC $00`; reported parent `words=["$7E:2000"]`, `caller_words=[]`, `max_dp_bytes=18`, callees `["$C00150"]`, shared child caller words `[0,14]`. Parent matrix: 3 D x 5 x 5 = 75 cases; checks parent A = X - A, parent X/Y, PLD C/V, shared scalar = child A - X, and guards. Rejections (5 configurations, all `UnsupportedLeaf`): parent initializing only `$00` or only `$0E` (`unbound local_14`/`unbound local_0` at JSL), `BEQ` branch bypassing either initialization then joining at JSL (same unbound-local errors), and child reading incoming D+`$10` (DP `$12`, rejected as `overlapping or external DP word`; both nodes blocked, compiled/discovered empty). PASS: `python3 -m unittest -v tools.port.test_dp_arguments` (3 tests, 0.177s), `make`, `make -C port contracts`, `git diff --check`. Unsupported forms: partial or branch-merged parent initialization of any needed caller word; child DP argument outside the 16-byte incoming-D window (`D+$10`). Limitations: synthetic host-only compiler/ABI coverage; no production, ledger, cartridge, emulator, hardware or gameplay claims. `QUEUED.md` edit left unstaged because inherited uncommitted/concurrent queue rewrites mix all worker sections and this slot's hunk cannot be isolated against HEAD; the test module is committed separately (`99f99b2`).

### Archived M8 scalar tests

**Archived status:** DONE (`86b6a11`)

**Goal:** Extend ROM-free compiler coverage for M8 memory and accumulator
semantics. Edit only new `tools/port/test_byte_scalar.py` and this slot.
Read `native_leaf.py`, `native_calls.py`, `test_native_leaf.py`. Use the
existing `probe_leaf(..., frameless=True)`, `bind_probe` and `lower` with
strict host cc and ctypes. Use synthetic inputs, no game addresses.

1. Compile `REP #$31; SEP #$20; LDA $2100; STA $2200; STZ $2300;
   REP #$20; RTL`. These are DBR=$7E scalar words in a synthetic test,
   not PPU. With distinct high bytes prove hidden B, neighbor preservation,
   low-byte N/Z, inherited V, cleared carry, X/Y and out[] sentinels.
2. Test `XBA` around an M8 immediate load, including low-byte sign,
   zero and the full final word. Use at least 8 input words, low bytes
   00/01/7F/80/FF, and all 16 incoming N/V/Z/C combinations. Require
   rejection of a branch around SEP joining a byte load with conflicting
   M widths and an overlapping pair of absolute scalar slots. No production
   edits or ledger claims. Run `python3 -m unittest -v tools.port.test_byte_scalar`
   and the shared checks. Record matrix size, guards and limitations.

**Result:** `tools/port/test_byte_scalar.py` only (plus this slot). Synthetic bytes at synthetic `$C0:0000` extents with no game addresses, using `probe_leaf(..., frameless=True)`, `bind_probe` and `lower`, strict host `cc -std=c11 -Werror -Wall -Wextra -shared -fPIC` and ctypes; `GUARD_BEFORE=0xA55A`/`GUARD_AFTER=0x5AA5` sentinels bracket every `out[]` buffer. (1) `REP #$31; SEP #$20; LDA $2100; STA $2200; STZ $2300; REP #$20; RTL`: slots `(0x2100, 0x2200, 0x2300)`, 6 A words (3 high bytes x 2 low bytes) x 10 source words (2 high bytes x low bytes 00/01/7F/80/FF) x 2 STA words x 2 STZ words x 2 X/Y pairs x 16 N/V/Z/C = 7,680 cases. Checks return A keeps incoming high byte with low byte from `$2100` (hidden B; incoming A low replaced), `$2200` high byte preserved with low byte from A and `$2300` high byte preserved with low byte 0 (neighbor preservation), `$2100` unchanged, low-byte N/Z from loaded byte, V inherited, C cleared (REP #$31), outgoing X/Y in `out[0]/out[1]`, and both sentinels. (2) `REP #$31; SEP #$20; XBA; LDA #imm; XBA; REP #$20; RTL`: 5 immediates (00/01/7F/80/FF) x 10 input words (>=8; low bytes cover 00/01/7F/80/FF) x 2 X/Y pairs x 16 incoming N/V/Z/C = 1,600 cases. Checks final word `(imm << 8) | input_low` (first XBA moves input low into hidden B, LDA M8 retains it; second XBA swaps it into the low byte, discarding the original high byte), final N from low bit 7, Z on low zero, V inherited, C cleared, X/Y and sentinels. (3) Rejected via `UnsupportedLeaf`: `BEQ +2` skipping `SEP #$20` before `LDA $2100` joins conflicting M8/M16 widths ("inconsistent width or temporary stack"); adjacent absolute slots `$2200/$2201` rejected as "overlapping or reserved scalar". PASS: `python3 -m unittest -v tools.port.test_byte_scalar` (3 tests, 0.602s), `make`, `make -C port contracts`, `git diff --check`. Limitations: synthetic host-only compiler/C coverage; no cartridge, emulator, hardware, gameplay, production or ledger claims. `QUEUED.md` edit left unstaged because the inherited uncommitted rewrite mixes all worker sections and this slot's hunk cannot be isolated against HEAD; the test module is committed separately.

### Archived cross-call checks

**Archived status:** DONE (`a3dd880`)

**Goal:** Add synthetic cross-call ABI checks in a new
`tools/port/test_call_abi.py` only. Read `native_leaf.py`, `native_calls.py`
and `test_native_calls.py`. Use the host C fixture pattern, not game bytes.
Test a private-frame M16/X16 caller that stores a word, calls a second
private-frame routine via JSL and reuses its own word after return.
For a no-PHA child verify the result uses the child's actual incoming D
(original D minus parent allocation), not a fixed probe value. Check
registers, N/V/Z/C after PLD, shared scalar stores and output canaries over
at least three safe D values. Include rejection of a recursive two-node
graph. Run `python3 -m unittest -v tools.port.test_call_abi` and the shared
checks. No production or ledger edits.

**Result:** Pending.

### Archived frameless assignment

**Archived status:** DONE (`29d0257`)

**Goal** Exercise frameless M16/X16 scalar leaves on the host. Edit only
`tools/port/test_native_leaf.py` and this slot. Read `native_leaf.py`,
`recompile.py` and existing ctypes fixtures. Use synthetic bytes only.

1. Use `probe_leaf`, `bind_probe` and `lower` with the frameless ABI to
   compile REP #$31, STA abs, RTL and REP #$31, LDA abs, CMP #$8000,
   RTS. With the existing strict cc flags and ctypes, check A/X/Y,
   P & $C3 and the bound word over WORDS and all 16 incoming N/V/Z/C
   combinations. The store preserves N/V/Z, clears C and writes A.
   CMP preserves V, sets C on unsigned >=, N from the wrapped difference
   and Z on equality. Use independent sentinel words around the output.
2. Check a forward branch using an inherited flag before any load,
   including the untaken path. Reject a direct-page access, an unmatched
   PLD and a width change in a frameless leaf. No production changes or
   gameplay claims. Run `python3 -m unittest -v tools.port.test_native_leaf`
   and the shared checks. Record matrix sizes and scope here.
3. In the same test module compile a frameless branch to the final RTS
   and a branch to the final RTL using the matching call convention.
   Exercise both paths with opposite incoming Z. Require wrong return
   kinds and branches into an immediate operand to fail closed. Verify
   REP #$31 clears incoming carry even when the first instruction is BCS.
   Include these cases in the same test run and result.

**Result:** Pending.

### Previous deepseek results

**Goal:** Verify the generated signed branches using host-compiled synthetic
leaves. Edit only `tools/port/test_native_leaf.py` and this slot. Read
`tools/port/native_leaf.py` and the existing host `cc`/ctypes test.
No ROM, emulation, new ABI, source-address or ledger claims.

1. Generate two M16/X16 synthetic bodies with `compile_body`: `STX $02`,
   `CLC; ADC $02` or `SEC; SBC $02`, then forward `BVC`/`BMI` and
   `BVS`/`BPL` branches selecting distinct word constants for N/V outcomes.
   Ensure no flag-changing instruction separates either branch from its
   tested operation. Verify with the existing warning-as-error C flags.
2. Independently compute the mathematical signed result before truncation
   (overflow outside -32768..32767) and N from bit 15 after truncation.
   Cross all pairs of 0, 1, 2, 0x7ffe, 0x7fff, 0x8000, 0x8001, 0xfffe,
   0xffff for both operations. Also test XBA followed by BMI uses bit 7
   of the exchanged low byte, not bit 15 of the word. Avoid source-text
   assertions on C. Run `python3 -m unittest -v tools.port.test_native_leaf`
   and shared gates. Preserve all other tests.
3. In the same test module add one ROM-free `CallBinding` test. On a
   synthetic saved-A frame use STX $02, STA $04, a bound JSL consuming
   A and local_2, then LDA $04 and PLD/RTS. Provide a C stub that stores
   its two uint16_t args into distinct observable cells. For all 81 pairs
   above, check both arguments in order and the original A return. The
   JSL must execute exactly once per call. This is a synthetic ABI test,
   not source evidence. Do not change production or `test_recompile.py`.

**Result:** Completed by Astra at user request. Host-compiled M16/X16
fixtures passed 81 ADC and 81 SBC signed N/V cases, 13 XBA/BMI cases,
and 81 bound JSL calls checking argument order, exactly one call and
restored A. `python3 -m unittest -v tools.port.test_native_leaf` (6 tests),
`make`, `make -C port contracts` and `git diff --check` passed. Synthetic
host coverage only; no production, cartridge or ledger changes.

### Previous deepseek assignment — field ABI

**Status:** DONE

**Goal:** Exercise the new compiled field interface through the existing
Unicorn caller. Edit only `tools/port/check_reset_thumb.py` and this slot.
Read `port/eb_intro.[ch]`, `tools/port/compile_field.py` and `check_field.py`.
Native ABI tests only. The source lookup is $C0:7477 M16/X16 DBR=$7E
PBR=$C0, returning M8. No new source claims or ledger edits.

1. Construct a synthetic compact map with 1,281 halfword offsets followed
   by two-halfword records. Keep it separate from a guarded position and
   a full 4,096-byte ring within the existing 8 KiB scratch RAM. Verify
   first-match ordering on duplicate coordinates, end-of-sector misses,
   first and last sectors, null map and out-of-world x=1024 or y=1280.
2. Use the same west and east contact origins as the current door checks.
   With `eb_walk_field`, assert a type-2 match returns 0x20000 | argument
   with no movement. Changing just the kind to 1 or shifting the entry
   to a different sector with the same ring cell must suppress dispatch.
   Check clear-floor movement, blocked first probe and null/invalid input
   guards. Verify map, ring, canaries and SRAM writes after each case.
3. Run `make -C port reset-thumb-check` and shared gates. Report case counts.

**Result:** Completed by Astra while Deepseek was unavailable. Nine synthetic
Thumb lookups and twelve guarded steps passed, including duplicate ordering,
edge sectors, aliases, both door directions, slides, clear and blocked floors,
null pointers and invalid directions. The scratch snapshot and SRAM write
log remained intact outside expected position changes. Passed `make -C port
reset-thumb-check field-check`, `make`, contracts and diff checks. No hardware run.

### Previous deepseek assignment — Thumb walk guards

**Status:** DONE

**Goal:** Small follow-up when quota permits. Extend the existing Thumb
walk guard checks only in `tools/port/check_reset_thumb.py` and this slot.
Read `port/eb_intro.{c,h}`. Exercise the native guard of `eb_walk_to_door`
before either axis calculation: null position, null ring, directions 8 and
`0xffff`. Each must return 0; compare guarded position, 4096-byte ring,
door pair and SRAM write log before/after. Use explicitly separate scratch
regions. Also exercise a valid due-east step on a zero-filled ring with a
null door (valid optional argument): return 1, add exactly 90112 to 16.16
x including fractional carry, y unchanged. Use the existing Thumb caller,
no new host ABI or trace. These guards are native, **not** new SNES claims.
Run `make -C port reset-thumb-check` and shared gates. Preserve prior notes.

**Result:** Extended compiled-Thumb `eb_walk_to_door` native-guard coverage in `tools/port/check_reset_thumb.py` only (plus this slot): explicit separate scratch regions for a guard-framed 8-byte position, a 4096-byte patterned ring and a guard-framed door pair. Four rejection calls (null position, null ring, direction 8, direction `0xffff`) each returned 0 with the guarded position, entire 4096-byte ring, door pair/guards and SRAM write log byte-identical before/after. A valid due-east step on a zero-filled ring with the null optional door returned 1 and advanced 16.16 x `0x0002a000`→`0x00040000` (delta 90112 with fractional carry), leaving y (`0x0003c000`), ring zeros, position guards, door scratch and SRAM unchanged. Existing flag/queue/walk/door/lamp/file tests preserved. PASS: `make -C port reset-thumb-check` (new `Thumb: eb_walk_to_door 4 native guards and due-east fractional-carry step passed` line plus previous lines), `make`, `make -C port contracts`, `git diff --check`. Limitation: synthetic Unicorn-hosted Thumb only, no hardware; native guard behavior only, no new SNES/source/contract/ledger claim or host ABI/trace.

### Previous deepseek assignment — Thumb flag and lamp coverage

**Status:** DONE

**Goal:** Verify the event flag helper directly on Thumb before broadening
the event engine. Edit only `tools/port/check_reset_thumb.py` and this
slot. Read `port/eb_intro.[ch]`, `tools/port/hal_smoke.c` flag tests,
`Intro` in `tools/port/check_file_menu.py` and ledger `$C2:165E`
M16/X16 DBR=$7E PBR=$C2. No new CPU or script claims.

1. Exercise `eb_intro_set_flag` via the existing Unicorn `call` and
   patterned `Intro` bytes, using `Intro.flags.offset` and field size.
   Independently compute one-based byte/bit masks in Python. For every
   in-range ID check set with `$0100`, repeated set with 1, clear with 0,
   repeated clear. Include a clear resulting in a zero byte.
2. Reject null, 0, first out of range and `$FFFF`; check native returns,
   entire structure, guard bytes either side and absence of SRAM writes.
   Preserve existing dequeue/reset/scene tests.
3. Extend the EBBR branch of the existing Thumb intro test after the first
   scroll segment. Verify the new `eb_intro_loaded` barrier rejects
   `EB_INTRO_TEXT` with y=32, y=959, y=960 with nonzero scroll, wrong
   foreground and wrong script bank with no mutation. At y=960, scroll=0,
   `$F3:FEBE` and queued kind 8 `$F3:FFA6`, compare the successful read,
   current, pending, resume and phase to an independent expected `Intro`.
   Reject a repeated load. This is only the verified `$C0:75DD`
   M16/X16 DBR=$7E PBR=$C0 cold queue projection, not the flag program.
4. In the same file verify `eb_lamp_start` and `eb_lamp_step` in Unicorn.
   Use EBBR only; read `tools/port/{beginnings_art,check_file_menu}.py`
   (`lamp_event`/`check_lamp`) for the tables, ctypes layout and verified
   `$F8:6EC5` and `$C4:1EFF/1FFF/7044` M16/X16 DBR=$7E PBR=$F8/$C4
   respectively. Use the known integer target (7980,3416), packed vectors
   and slopes from `lamp_event` in non-overlapping RAM. Compare all 177
   successful steps byte-for-byte to host C, then two stationary zero
   returns. Independently assert final x=`0x1f39edf6`, y=`0x0d526e00`
   and no changes to hero, ROM-derived table copies or SRAM.
   Do not change source contracts or infer new event behavior. Run
   `make -C port reset-thumb-check menu-check` plus shared gates.

**Result:** Added compiled-Thumb verification in `tools/port/check_reset_thumb.py` only (plus this slot): `eb_intro_set_flag` `$C2:165E` over all 472 IDs (computed from `Intro.flags.offset`/`.size`; independent one-based byte/bit masks): 472×4 valid calls with `$0100`/1/0/0 writing full patterned `Intro`+16-byte guards, plus ID 17 clear-to-zero; 10 rejection calls covering null, 0, 473 and `$FFFF` with 0/nonzero values returned 0 with entire structure/guards unchanged and no SRAM writes. EBBR post-scroll barrier rejects y=32, y=959, y=960+scroll=1, wrong foreground and wrong script bank with no mutation; y=960/scroll=0/`$F3FEBE`/kind-8 `$F3FFA6` succeeds with independent expected `Intro` (read=1, current=8, pending=0, resume=`$F3FFA6`, phase=5), and repeated load rejects unchanged. Lamp checks compare `eb_lamp_start` and all 177 successful `eb_lamp_step` calls byte-for-byte against host C using EBBR `lamp_event` vectors/slopes in guarded non-overlapping RAM and hero (7980,3416); final position independently equals (`0x1f39edf6`,`0x0d526e00`), two stationary calls return 0, and hero/table copies/SRAM/guards are unchanged. Existing dequeue/reset/scene/walk/file-action tests preserved. PASS: `make -C port reset-thumb-check menu-check` (new Thumb lines plus menu-check ebbr 768 / ebgsb 696 map decisions and lamp/swirl evidence), `make`, `make -C port contracts`, `git diff --check`. Limitation: synthetic Unicorn-hosted Thumb only, no hardware; EBBR barrier is only verified `$C0:75DD` M16/X16 DBR=$7E PBR=$C0 cold queue projection, not the `$F3:FFA6` flag program; no source/contract/ledger changes.

## flint

**Status:** PENDING

**Goal:** Exercise the shared banked and flat HiROM emitter in new
`tools/port/test_hirom_emitter.py` and this slot only. Read
`tools/disasm/hirom.py` and `tools/port/test_hirom_frontend.py`.
Use synthetic two-bank bytes and explicit trace roots only. Include a
bank-end instruction, a branch with a label, an all-data bank and
nonzero gaps. Rebuild both layouts with the installed tools/bin/asar
in separate temporary folders, compare complete bytes and the ordered
unclassified streams. Check that a preexisting longer rebuilt.sfc is
truncated. These tests run under the full gate with Asar installed.
Run `python3 -m unittest -v tools.port.test_hirom_emitter` and shared
checks. No edits to compiler, Makefile, real outputs or ledger.

**Result:** Pending.

### Archived BPS reader tests

**Archived status:** DONE

**Goal:** Cover the tracked BPS reader with malformed but correctly
checksummed synthetic streams. Edit only new `tools/port/test_bps.py`
and this slot. Read `tools/port/{bps,collection_delta,test_collection_delta}.py`.
Build tiny BPS1 fixtures from biased integers, source/target CRCs and
recomputed patch CRC so malformed commands reach the intended checks.
Require ValueError for truncated metadata or literal, unterminated
integer, target overflow, source-copy overrun, target-copy before any
output, negative copy offset and bad final target CRC. Include valid
overlapping TargetCopy and nonempty metadata controls. No ROMs, shared
outputs, production edits or ledger changes. Run
`python3 -m unittest -v tools.port.test_bps tools.port.test_collection_delta`
and shared checks. Record the cases and remaining limits here.

**Result:** New `tools/port/test_bps.py` only (plus this slot). Synthetic tiny BPS1 fixtures built from `number` (biased integers), source/target CRC32s and recomputed patch CRC (source CRC at `[-12:-8]`, target CRC at `[-8:-4]`, patch CRC at `[-4:]`). Valid controls: mode 0 sequential source copy, mode 1 literal, mode 2 source copy at offset, mode 3 target copy at offset and backward, plus a self-overlapping TargetCopy (count 8 from a 1-byte output) with nonempty metadata `\x01\x02`. Malformed cases assert the exact reader messages: truncated metadata (declared 4 with none / declared 2 with one byte), truncated literal, unterminated integer, target overflow, source-copy overrun (offset+count > source), target-copy before any output (mode 3 first), negative copy offset, and bad final target CRC (target CRC byte flipped, patch CRC recomputed). PASS: `python3 -m unittest -v tools.port.test_bps tools.port.test_collection_delta` (16 tests: 11 new + 5 collection_delta), `python3 -m unittest discover -s tools/port -t . -p 'test_bps.py'` (11 tests), `make`, `make -C port contracts`, `git diff --check`. Limitations: synthetic host-only; no ROMs, shared outputs, production edits, ledger or emulator/hardware claims. QUEUED.md edit left unstaged because the inherited uncommitted rewrite mixes all worker sections and this slot's hunk cannot be isolated against HEAD.

### Archived return-width limits

**Archived status:** DONE (`d88a999`)

**Goal:** Stress the conservative limits of the new return-width analysis.
Only edit new `tools/port/test_return_limits.py` and this slot. Read
`tools/disasm/{return_widths,hirom,opcodes}.py`. Test `ReturnWidths.summary`
using `hirom.offset`, synthetic 64 KiB inputs at canonical C0 addresses,
no game bytes. Use `ALL` for all four possible P & $30 values. Require
`ALL` for an indirect jump, XCE, wrong RTS/RTL kind, an immediate of
unknown width, a branch into an operand, an unresolved recursive cycle
without a forced width after the call, and a straight-line body beyond
the analysis limit. Include a control where REP #$30 *after* a call to
an opaque target establishes both bits again, and a paired return where
only the M bit is common. Test that cache keys distinguish return kinds
and incoming M/X sets. This task covers refusal/ambiguity in the analysis,
not gameplay, compiler lowering or instruction-emitter changes. Run
`python3 -m unittest -v tools.port.test_return_limits` and shared checks.
No shared build outputs, production or ledger changes.

**Result:** New `tools/port/test_return_limits.py` only (plus this slot).
PASS: `python3 -m unittest -v tools.port.test_return_limits` (19 tests),
`make`, `make -C port contracts`, `git diff --check`. Synthetic 64 KiB
images at canonical $C0 addresses via `hirom.offset`; `ReturnWidths.summary`
refusal/ambiguity cases (indirect jump, XCE, wrong RTS/RTL kind, unknown-width
immediate, branch into an operand, unresolved recursive cycle, straight-line
body beyond the limit) require `ALL`; REP #$30 after a call to an opaque target
establishes both bits (control without REP stays `ALL`); paired return keeps
only the M bit common; cache keys distinguish return kind and incoming M/X sets.
No production, ledger or shared build output changes.

### Archived HiROM trace tests

**Archived status:** DONE (`c9fd5fa`)

**Goal:** Add ROM-free tests in a new `tools/port/test_hirom_frontend.py`
only. Read `tools/disasm/hirom.py` and `tools/port/earthbound_profile.py`.
Use synthetic images with explicit `trace` roots, not the real engine
signature. Test M/X propagation across SEP/REP and PHP/PLP, a profile
return mask after JSL, an indirect jump, an out-of-cartridge target,
overlapping instructions and conflicting immediate widths. Assert byte
ownership and specific issues, not just counts. Test a wrong-size image
and wrong reset layout rejected by `analyze`. Run
`python3 -m unittest -v tools.port.test_hirom_frontend` and shared checks.
No production or ledger edits.

**Result:** Pending.

### Archived event and walk assignment

**Archived status:** DONE (`509cd72`)

**Goal** Strengthen the event reference tests. Edit only
`tools/port/test_event_trace.py` and this slot. Read `event_trace.py`,
`fidelity.py` and the current synthetic RAM/queue fixture.

1. Independently seed all four interleaved records with distinct nonzero
   high and low script halves and distinct 16-bit kinds. Flip each of
   the 14 projected fields separately on the native side for both games.
   Check the observer's first divergence field, tick, keys, expected and
   actual against the fixture, including the two different flag offsets.
   Prove changing the unselected title's flag alone cannot affect a match.
2. Cover empty, truncated, overlong and wrong-title references, repeated
   and out-of-order ticks and an attempt beyond the last field. Verify
   invalid streams cannot advance the count. Use temporary synthetic
   data only. Run `python3 -m unittest -v tools.port.test_event_trace`
   and the shared checks. Record counts and limitations here.
3. Also edit `tools/port/test_walk_paths.py` only for a two-link synthetic
   regression. Use independent fake memory per link, match the first
   several inputs and change just the second link's movement return
   on release without changing its coordinates. Assert failure at that
   tick with the correct link digest, input mask and both result tuples.
   Check that neither link is reseeded between inputs. Run
   `python3 -m unittest -v tools.port.test_walk_paths` too.

**Result:** Pending.

### Previous flint results

**Goal:** Add independent synthetic regression checks for the PCM oracle.
Edit only new `tools/port/test_audio_reference.py`, new
`tools/port/test_opening_scripts.py` and this slot. Read
`tools/port/check_audio.py`, `tools/port/audio_probe.c` and
`port/gba/eb_audio.{c,h}`. No audio files, game material, hardware,
external tools or new packages. Test `reference(mode, frame)` only for audio.

1. Compute expected output with a stateful 16.16 phase accumulator per
   voice, wrapping every 256 samples. Use the synthetic probe's specified
   LCG and signed PCM conversion; do not import the tested helper's
   internal logic or copy its direct frame-index formula. For frames
   0, 1, 2 and 63 compare **every byte** for modes 1..4. Confirm silence
   on the unused side, signed conversion, negative rounding and that mono
   averages before quantization, not the already rounded stereo streams.
   The synthetic signal does not demonstrate saturation; note that gap.
2. Run `python3 -m unittest -v tools.port.test_audio_reference` and shared
   gates. Report evidence here. Astra will add the module to the build.
   Do not change the real probe or claim gameplay audio coverage.
3. Separately, add synthetic ROM-free rejection cases for `opening_scripts`
   from `tools/port/compile_queue.py`. Use a zeroed bytearray (no local
   ROMs), `struct.pack_into` and artificial script locations. Exercise
   wrong EBBR gate, nonzero EBGSB return script, malformed condition and
   enqueue opcodes, invalid queued target, and wrong delayed effect.
   Require `UnsupportedLeaf` on each. Check that changing only the valid
   wait operand changes the reported wait. No production edits. Run
   `python3 -m unittest -v tools.port.test_opening_scripts` and shared gates.

**Result:** Added ROM-free `tools/port/test_audio_reference.py` and `tools/port/test_opening_scripts.py` (new files only; this slot only). Audio: independent oracle computes 8 voice PCM streams with the probe's specified LCG (seed=1, continuous across voices) and signed conversion (`((seed>>24)^128)-128`), then advances a stateful 16.16 phase accumulator per voice sequentially from frame 0 with wrap every 256 samples (`length=256<<16`, step=`32768+7439*voice`)—no direct frame-index formula and no internal helper logic copied. For frames 0,1,2,63 and modes 1..4 compared every byte of both returned channels against `reference(mode, frame)` (304 samples each). Confirmed unused-side silence (mode 1 right, mode 2 left all-zero while active side nonzero), signed conversion/range, and arithmetic negative rounding (`-1>>8==-1`, `-256>>8==-1`, `-257>>8==-2`, saturation to -128). Confirmed mono averages raw left+right sums before quantization (explicit diverging case 511/1: raw-avg-then-quantize=1 vs quantized-then-avg=0) and mode 4 returns original right sum as channel 1 while mono channel matches raw-averaged oracle. Synthetic signal does not demonstrate saturation/clipping at mix output (gap noted; no saturation claim). Opening scripts: synthetic zeroed bytearrays + `struct.pack_into` + artificial locations only. Rejections requiring `UnsupportedLeaf`: wrong EBBR gate, wrong EBGSB entry/return gates, nonzero EBGSB return script pointer, malformed EBBR/EBGSB condition and enqueue opcodes, invalid EBGSB queued target (wrong target opcode), wrong EBGSB delayed effect. Valid EBGSB wait-operand-only change (0x05->0x3C) changed reported `light_wait` while script/target bytes before and after the wait byte remained identical. PASS: `python3 -m unittest -v tools.port.test_audio_reference` (4 tests, 0.387s, OK). `python3 -m unittest -v tools.port.test_opening_scripts` (13 tests, 0.005s, OK). `make` PASS. `make -C port contracts` PASS. `git diff --check` PASS. Limitations: synthetic/unit-only; no audio files, game material, hardware/emulator, real probe changes, or gameplay audio coverage claim; build not wired (Astra to add module).

### Previous flint assignment — map conversion

**Status:** DONE

**Goal:** Guard the automatic map converter with ROM-free tests. Edit
only new `tools/port/test_field_maps.py` and this slot. Read
`tools/port/compile_field.py`, `native_leaf.py` and `port/eb_intro.c`.
Use `unittest`, synthetic bytearrays and `struct.pack_into` only.

1. Point all 1,280 sectors at an empty bank-zero high mirror in a synthetic
   4 MiB input. Put distinct records in sectors 0, 31, 32 and 1279 via
   full HiROM pointers. Include a duplicate cell and a shared list. Check
   the full ordered decoded records and the emitted halfword offsets, keys,
   kinds and arguments against independently constructed expected values.
2. Assert `UnsupportedLeaf` for a truncated image, invalid bank mapping,
   split count, bank-crossing record list, local x/y=32, kind=8, wrong
   sector count and overflow of the packed 16-bit index. Include the exact
   last legal bank-end boundary. No real inputs or generated artifacts.
3. Run `python3 -m unittest -v tools.port.test_field_maps` and shared gates.
   Record results here. Astra will integrate this module into the build.

**Result:** Added ROM-free `tools/port/test_field_maps.py` (only new file; this slot only). Synthetic 4 MiB bytearray with all 1,280 sectors defaulting to bank-zero high-mirror pointer `0x8000` (empty count at base `0x8000`); sectors 0/31/32/1279 pointed at full HiROM pointers `0xC10000`/`0xC20000`/`0xC20000` (shared list)/`0xC30000` with distinct records and a duplicate cell in sector 0 (`(0,0,0,0x1111),(1,2,3,0x2222),(1,2,5,0x3333)`). `map_sectors` asserted for full ordered 1,280-sector decoded records (including shared sector 31/32 and duplicate cell). `pack_sectors` asserted for full halfword offsets, and packed keys/kinds/arguments checked independently from emitted words. Decode rejection cases: truncated image, invalid bank mapping, split count, bank-crossing record list, local x=32, local y=32, kind=8. Included exact last legal bank-end boundary (`pointer 0xC0FFFE`, count=0 => local+2==65536 accepted). Pack rejection cases: wrong sector count (empty list) and packed 16-bit index overflow (offsets[-1]=65537); also accepted exact 16-bit limit (offsets[-1]==65535). PASS: `python3 -m unittest -v tools.port.test_field_maps` (12 tests, 0.076s, OK). `make` PASS. `make -C port contracts` PASS. `git diff --check` PASS. Limitation: synthetic/unit coverage only, no real ROM inputs, no generated artifacts, no build integration (Astra to wire module into build), no hardware/emulator claims.

### Previous flint assignment — hardware staging

**Status:** DONE

**Goal:** When quota permits, add ROM-free hardware staging tests in
`tools/port/test_fidelity.py` only, plus this slot. Read `hardware_test.py`,
`fidelity.py` and `check_launcher_art.py` under `tools/port/`. Use temporary
files, synthetic non-game byte buffers, and mocks. No emulator, no real
header/logo, no `build/` or `hardware-test/` access.

1. Exercise `Fidelity(staged, sources, resources=...)` with the ROM outside
   the synthetic manifest directory. Assert it hashes the staged bytes
   and loads references only from resources. Cover changed reference bytes.
2. Exercise `hardware_test.stage` with mocked `replay` and a synthetic
   resources directory. Check success (bytes, checksum, report digest,
   no leaked temp folder) and failure (replay exception and mutated staged
   file must preserve a prior cartridge, checksum and adjacent `.sav`).
   Use a fresh directory for each case; the failure report can change.
3. Run `python3 -m unittest tools.port.test_fidelity` and shared gates.
   No production edits or new dependencies. Preserve prior notes.

**Result:** Added ROM-free staging coverage in `tools/port/test_fidelity.py`
only (plus this slot): two synthetic builders (`_stage_resources` writes a
manifest, `scene-frames.zip` and `ebbr/intro-timing.txt`; `_decoy_resources`
writes a look-alike beside the ROM with wrong patch digests) and the new
`HardwareStageTests` (5 tests, temporary dirs + `unittest.mock` only).
(1) `Fidelity(staged, sources, resources=...)` runs with the staged ROM in a
sibling directory that also holds the decoy manifest/frame cache/text
reference: construction succeeds (the decoy would fail it), `checks.folder`
is the resources directory, `report["sha256"]` equals the staged payload
digest and not a neighbouring buffer's, `report["manifest_sha256"]` equals
the resources manifest digest, and both the packed PNG and the on-disk text
reference resolve from resources with exact bytes. Changed reference bytes
are rejected: a frame-cache entry rewritten under its recorded digest and a
truncated `intro-timing.txt` each raise `changed source reference`.
(2) `hardware_test.stage` with `MENU_CART` patched to the synthetic
resources directory and `replay` mocked: success publishes the exact bytes,
writes `<name>.sha256` as `"<digest>  <name>\n"`, leaves only the cartridge
and checksum in the staging folder (no leaked temp directory), hands the
staged bytes/images/instance to `replay`, and records
`status=passed`, `sha256`, `cartridge=TEST.gba`, `manifest_sha256` and an
empty `frames` list in the resources report while writing no report into the
staging folder. With a fresh directory per case, a `replay` exception and a
`replay` that mutates the staged file each raise while a prior `TEST.gba`,
`TEST.sha256` and adjacent `TEST.sav` stay byte-identical and no temp folder
leaks (only the failure report differs; both asserted `status=failed`).
PASS: `python3 -m unittest -v tools.port.test_fidelity` (27 tests, 0 skips,
1.514s), `make`, `make -C port contracts`, `git diff --check`. Limitation:
synthetic host-only coverage, no emulator/hardware/ROM/header runs; no
production, Makefile, ledger, `build/` or `hardware-test/` edits (both
directories untouched by these tests). `tools/port/test_fidelity.py` left
unstaged: it already carries inherited uncommitted FRAME_CACHE/zip-reference,
preview and cache-migration work, and these tests need the equally
uncommitted `fidelity.py` frame-cache reader, so my hunks cannot be staged
green without staging another agent's files.

### Previous flint assignment — cache and mask tests

**Status:** DONE

**Goal:** Prevent incomplete cached asset manifests from silently dropping
one game's reference set; guard clean-source delta checks.
Edit only `tools/port/menu_probe.py`, `tools/port/test_fidelity.py`,
`tools/port/test_collection_source.py` and this slot. Read `scene_assets`,
`tools/port/menu_art.py`, `tools/port/fidelity.py`. No CPU contracts.

1. Factor cached output validation out of `scene_assets`. Require all three
   existing C headers, `ebbr/intro-timing.txt`, `ebgsb/onett-palette-ref.bin`,
   both titles' phase-zero PNGs (`ebbr/beginnings-title-0.png` and
   `ebgsb/giygas-title-0.png`) and at least one non-title PNG in **each**
   game directory. Preserve input digests and verify every output digest.
   Reject absolute paths, `..`, non-canonical names and PNGs not directly
   under one game. Invalid cache means **recapture**, not a test pass.
2. Add synthetic temporary-directory tests for a valid cache, a missing
   title or timing file, one game's missing scene entries, an altered byte,
   a missing file, malformed paths and malformed output types. No real cache
   changes in unit tests. Update the existing mock generator in
   `test_cache_revalidates_inputs_and_generated_bytes` to provide the new
   required structure. Do not hardcode image counts or weaken replay.
3. In `tools/port/test_fidelity.py`, fix the existing synthetic "diagonal"
   input (`right+left` is contradictory) to `up+right` with expected GBA
   mask 80. Preserve separate opposing-direction coverage where present.
   Assert the chronological mock calls for `advance`, not only their totals.
4. Read `tools/port/collection_source.py`. Add isolated tests under the
   existing temporary root verifying `clean_source()` requires a real input
   even when cached patched outputs exist. Absent default is `None` only
   with `required=False`; explicit missing path raises in both modes.
   Invalid default size/CRC must fail in both modes, never silently fall
   back. No real cartridge input, generated outputs or production changes
   to the delta workflow.
5. Add ROM-free synthetic tests in `tools/port/test_fidelity.py` for
   `swirl_windows` / `swirl_objects` in `tools/port/beginnings_art.py`.
   Build a minimal zero-filled mock image with 23 little-endian pointers
   at offset `0x20a040` to synthetic mode-1 and mode-4 tables. Include
   empty first and full last masks, clipped left/right, one-pixel spans,
   overlapping ranges, repeated rows vs per-line updates, and a mask
   clearing a previous bit. Independently reconstruct all 240×160 bits
   from the emitted changes and compare to intended geometry. Reject
   short/overlong row counts and invalid modes. No production edits here.
6. Run `python3 -m unittest -v tools.port.test_fidelity tools.port.test_collection_source`, `make collection-check`
   and shared gates. Report capture/reuse and both title results separately.

**Result:** Factored cached scene manifest validation into `canonical_scene_output`/`valid_scene_outputs` in `tools/port/menu_probe.py`; `scene_assets` still preserves input digests and verifies every output sha256. It now requires `eb_menu_art.h`, `eb_intro_art.h`, `eb_onett.h`, `ebbr/intro-timing.txt`, `ebgsb/onett-palette-ref.bin`, `ebbr/beginnings-title-0.png`, `ebgsb/giygas-title-0.png`, and at least one non-title PNG directly under each game; rejects absolute/`..`/`.`/backslash/non-canonical/extra-directory/root-PNG names and malformed manifest/output types; invalid cache falls through to recapture. Synthetic temp-dir tests (no real cache writes) cover valid reuse, missing required files/headers, per-game missing non-title PNGs, altered byte, missing listed file, 10 malformed path shapes and 9 malformed type/manifest cases; existing mock generator updated for the required structure. `tools/port/test_fidelity.py`: route diagonal `right+left` -> `up+right` with GBA mask 80 and explicit chronological `Fidelity.replay` advance calls; `Playback.advance` mock-call chronology asserted; swirl fixture (23 mode-1/4 tables at `0x20a040` pointers, 224 rows; empty first/full last, clipped/one-pixel/overlapping spans, repeated vs per-line controls incl count 128 and varying per-line rows, cleared-bit transition) reconstructs all 240×160 bits per frame from emitted changes and rejects short/overlong/invalid-mode tables. `tools/port/test_collection_source.py`: 3 new `CleanSourceTests` verify cached outputs present still require input when default absent (raises at required=True, `None` only required=False), explicit missing path raises both modes, and invalid default size/CRC raises both modes. PASS: `python3 -m unittest -v tools.port.test_fidelity tools.port.test_collection_source` (36 tests, 0 skips, 1.372s); `make collection-check` (capture/reuse: `menu_probe --both` reported `Reusing 1267 verified scene resources`, no recapture; EBBR launcher: `beginnings: title margins and 6 phase(s) verified`, 29 source crops/835 one-step differences, 39 transition/254 bedroom, 251 door/lamp, 151 swirl/349 battle frames, 1079 captured images checked, standalone EBBR verified; EBGSB launcher: `giygas: title margins and 1 phase(s) verified`, 131 bedroom/19 sleep-impact-dismount/16 palette+24 pan-caption crops, 183 captured images checked, standalone EBGSB verified; file-menu 1094 comparisons passed, menu-probe 1265 passed, fresh-process both-choice checks passed); `make`, `make -C port contracts`, `git diff --check` PASS. Limitation: synthetic unit coverage only, no hardware claims; no production changes to `collection_source.py`, delta workflow or `beginnings_art.py`; inherited `menu_probe.py`/`QUEUED.md` hunks preserved and left unstaged.

## iceman

**Status:** PENDING

**Goal:** Reconcile save verification in `docs/collection-checklist.md`
only, plus this slot. Read the save subsection of README and
`tools/port/{check_save_boot,check_save_replay,check_transfers,collection_report}.py`.
Describe separate cold SRAM ($EF:0B9E through $EF:0BF9), synthetic
linked transfer and two-process standalone menu evidence. Record exact
scope of the two 8 KiB partitions and the $C0:A11C alias at +$1FF0,
distinct from the preference bytes. The new checks do not establish
actual cartridge power-cycle retention, game progress saves, battery
health or full-game equivalence. Cite measured results only if present
in PROGRESS or a passing save-check report. Run shared checks, no
emulators, code, hardware, README or ledger edits.

**Result:** Pending.

### Archived source and BPS instructions

**Archived status:** DONE (`523a301`)

**Goal:** Reconcile the source and patch instructions in
`docs/port-inventory.md` only, plus this slot. First ensure your prior
`docs/native-compiler.md` task is committed separately if still outstanding.
Read README.md, Makefile, tools/port/{collection_source,collection_delta,
bps,collection_report}.py and tools/disasm/hirom.py. Describe banked
versus flat Asar products, fresh rebuilds, which local inputs are needed
to build versus apply the development BPS, and when the patch is cleared.
Keep the clean North American SNES EarthBound source and final single
BPS requirement explicit. Remove stale claims requiring the untracked
prototype for native targets. Check `make -n collection-dev-patch` and
`python3 -I tools/port/bps.py --help`, plus shared checks. No media,
emulators, code, ledger or new runtime claims.

**Result:** Committed prior outstanding `docs/native-compiler.md` change separately first (`c317154`, docs-only, 75 insertions; matched archived DP-arg/stat-growth task). Updated `docs/port-inventory.md` only: replaced the thin `collection_source.py` bullet and added "Source, patch, and rebuild instructions (development)" grounded in `collection_source.py`/`collection_delta.py`/`bps.py`/`hirom.py`/Makefile. Documents clean US source (`EarthBound (USA).sfc`, 3,145,728 bytes, CRC32 `DC9BB451`, `EARTHBOUND` default/local input), verified EBBR/EBGSB BPS inputs (`TEBC_PATCHES`/`Patches070326.zip`, source/target CRC checks), fresh rebuild vs reuse behavior (`prepare()` writes when source present/explicit; otherwise reuses only checksum-verified existing patched outputs), banked vs flat Asar products (`HiROMEmitter.rebuild`: banked=`main.asm`+`bankC0..asm`+`unclassified.bin`, flat=`source.asm`+`data.bin`, both byte-verified against input), local inputs needed to build patched images/native dev outputs vs apply dev BPS (apply needs only clean US source + BPS data + patcher/`python3 -I tools/port/bps.py`; no untracked `collection/` prototype/Asar/ARM toolchain), and dev-patch clearing/keeping (`collection-check-start` removes `collection-check.json` and `collection-dev.bps`; `collection-patch-check` round-trip only; `collection-dev-patch` saves only after passing gate+round-trip). Kept planned release explicit as a single `The EarthBound Collection.bps` against clean North American SNES EarthBound source; no release patch available. No stale "untracked prototype required for native targets" claim found in `docs/port-inventory.md`; added explicit "not required" statements for the untracked `collection/` prototype in build/apply contexts.
Checks: `make -n collection-dev-patch` (dry-run shows check-start clears dev patch/check json, full collection-check sequence, then `collection_delta --save-dev`); `python3 -I tools/port/bps.py --help` (expected usage/output path must not exist); `make` PASS; `make -C port contracts` PASS; `git diff --check` PASS. No emulators, no code/build-rule/ledger/media changes, no new runtime claims. QUEUED.md was already dirty from inherited uncommitted changes before this run; this slot edit is left unstaged because it cannot be isolated from unrelated QUEUED.md hunks.

### Archived growth ABI documentation

**Archived status:** DONE

**Goal:** Update only `docs/native-compiler.md` and this slot for the
verified incoming-D and stat-growth milestone. Read the latest PROGRESS
section and `tools/port/{native_calls,compile_field,check_live,check_field,
snes_to_gba}.py`. Document the distinction between `words` and
`caller_words`, incoming versus adjusted D, byte packing, maximum nested
depth and why partial initialization blocks lowering. Explain the $C1:D08B
M16/X16 DBR=$7E PBR=$C1 JSR contract, the four-weight specialization,
the level restriction, early bypass and which outputs are tested on
each link versus the isolated probe. Verify the example REQUIRE syntax
with `make -n snes-to-gba ASM=demo.asm ROM=demo.sfc REQUIRE="C1D08B C45F7B"`
and the shared checks. No emulators, new evidence, ledger or code changes.

**Result:** Updated `docs/native-compiler.md` only (docs-only; no code/ledger/build-rule/emulator changes). Added two factual sections from the verified incoming-D/stat-growth milestone and current compiler code: (1) packed DP frames/caller args — `words` (absolute scalar slots, address order) vs `caller_words` (incoming-D-relative `D+$..` offsets, read-only after scalar slots), incoming D vs adjusted D (`TDC;ADC #-size;TCD`, locals below incoming D), byte-packing rules (exact same-span reuse; odd word allowed only after a byte when immediately masked by `AND #$00FF`; unaligned word view only over two adjacent aligned scalar words), `max_dp_bytes`/nested-depth limit (`>$100` rejected), and why partial initialization blocks lowering (unbound reads / join keeps only facts initialized on all edges / nested call args must be initialized). (2) `$C1:D08B` stat-growth specialization — ledger contract M16/X16 DBR=$7E PBR=$C1 JSR, A=level, rate/current packed at incoming D+`$0E/$0F`, narrow native party binding (checked 4-byte `$C3:F2B1` weight window, levels 1..26 else `UINT16_MAX`, only A + two RNG words escape; caller D/flags/scratch not gameplay ABI), and test split: each linked cartridge (`menu-cart`/`menu-probe`, `check_field`) compares return A + two persisted RNG words vs SNES9x for valid cases and checks invalid levels return `UINT16_MAX` with guarded state unchanged; isolated Thumb party probe covers stateful growth + draw/roll routine-level comparisons (not reset/interrupt/audio/save/hardware/whole-game certification). Verified: `make -n snes-to-gba ASM=demo.asm ROM=demo.sfc REQUIRE="C1D08B C45F7B"` expands to `python3 -m tools.port.snes_to_gba --rom "demo.sfc" --asm "demo.asm" --require C1D08B --require C45F7B --collection-dev`; `python3 -m tools.port.snes_to_gba --help` OK. PASS: `make`, `make -C port contracts`, `git diff --check`. No emulators run. QUEUED.md left unstaged (inherited uncommitted rewrite mixes other worker sections; this slot hunk cannot be isolated safely); docs commit contains only `docs/native-compiler.md`.

### Archived compiler operator guide

**Archived status:** DONE (`8c9a8f3`)

**Goal:** Write a concise standalone `docs/native-compiler.md` operator
guide and update only this slot. No edits to existing docs, README, code
or ledger. Read `tools/port/{snes_to_gba,earthbound_profile,native_calls}.py`,
`tools/disasm/hirom.py`, README and Makefile. Document input requirements,
trusted Asar files versus raw patched images, where the include paths resolve,
`--sha256`, `--require`, object and paired output paths, and how to diagnose
assembly byte divergence, missing roots, width/return conflicts, dependency
blockers, and failed comparisons. Include a short decision table for the
report fields (`blocked_calls` static counts vs live counts, `uncompiled_vectors`,
`missing_required`, `unit_sha256` and `release_verified`). No hardcoded moving
counts, invented outputs or whole-game claims. Verify CLI examples with
`python3 -m tools.port.snes_to_gba --help` and `make -n snes-native ROM=demo.sfc`
plus shared checks. Do not run emulators or touch shared compiler outputs.

**Result:** Added new standalone `docs/native-compiler.md` (docs-only; no existing docs/README/code/ledger edits). Guide documents raw unheadered 3/4 MiB FastROM HiROM + `earthbound-us-dc9bb451` reset-layout input requirements (engine-layout check, not BPS provenance), trusted Asar `--asm` use with `--rom`/`--sha256` rules, Asar cwd/include resolution (`assembly.parent`), empty-output assembly/reference SHA-256 mismatch reporting, emitted rebuild (`source.asm`/`data.bin`) byte-exactness check, `--sha256`/repeatable `--require`, object output paths (`build/ports/earthbound-us-dc9bb451/<input-sha256>/objects/`) and `--collection-dev` verified-revision-only dev link path/guards (disposable save dir, not a generic cartridge backend). Includes diagnosis for assembly byte divergence, missing roots/graph issues, width/return conflicts, dependency blockers, and failed comparisons, plus a decision table for `blocked_calls` (static decoded call-site counts, not live/gameplay frequency), `uncompiled_vectors`, `missing_required`, `unit_sha256`, `release_verified` and related report fields. No hardcoded moving counts, invented outputs, or whole-game/reset/interrupt/audio/save/hardware claims. Verified CLI examples: `python3 -m tools.port.snes_to_gba --help` and `make -n snes-native ROM=demo.sfc` (expands to `python3 -m tools.port.snes_to_gba --rom "demo.sfc"`). PASS: `make`, `make -C port contracts`, `git diff --check`. No emulators run; no shared compiler outputs touched. QUEUED.md left unstaged because inherited uncommitted QUEUED.md changes mix other worker sections and this slot hunk cannot be isolated safely.

### Archived shared compiler coverage

**Archived status:** DONE (`1d5c114`)

**Goal:** Update only `docs/port-inventory.md` and
`docs/collection-checklist.md` for the shared compiler. Read README,
`tools/port/{snes_to_gba,native_calls,compile_field,check_live}.py` and
the latest progress and ledger. Explain single-image objects vs. the
paired development link, the transitive unit hash, shared-return watch
groups and the generated party binding. Distinguish automatic probes,
linked state checks and end-to-end playback. Do not imply that the
compiler handles reset or that a new hack automatically gets a game
cartridge. Check examples against `python3 -m tools.port.snes_to_gba --help`
and run the shared checks. No code, ledger or release changes.

**Result:** Pending.

### Archived coverage documentation assignment

**Archived status:** DONE (`37e55d8`)

**Goal** Reconcile the automatic fidelity documentation with the current
build. Edit only `docs/port-inventory.md`, `docs/collection-checklist.md`
and this slot. Read the last compiler milestone in `PROGRESS.md`,
`tools/port/{native_leaf,recompile,check_live,check_field,compile_field}.py`,
the root Makefile and the flag ledger.

1. Distinguish private-frame PLD flag behavior from frameless REP #$31
   entry and return behavior. Document the probe ABI, generated input
   coverage, live watch limits and what is actually linked. Keep the
   synthetic reset, live caller and mGBA evidence distinct.
2. Check both games' cold launch/dequeue descriptions, including older
   EBGSB-only statements, against `port/eb_intro.c`. Mark historical
   numbers as such and cite only verified counts. Document automatic
   test discovery and how to reproduce a failure. No new evidence,
   ledger or release claims. Run shared checks plus
   `python3 -m unittest -v tools.port.test_live`.
3. Read `tools/port/{walk_paths,check_walk_video}.py` and document
   generated movement and visual coverage separately. Explain the
   continuous button replay, temporary in-memory branches, host-only
   checkpoints and the difference between the full gate and the shorter
   launcher check. Use the same two docs. Avoid extrapolating timing
   rules from either initial room to other maps.

**Result:** Pending.

### Previous iceman results

**Goal:** Update only `docs/port-inventory.md`, `docs/collection-checklist.md`
and this slot for the isolated native audio budget probe. Read
`port/gba/eb_audio.{h,c}`, `tools/port/{audio_probe.c,check_audio.py}`,
`Makefile`, README and the stereo budget entry in PROGRESS.

1. Identify the command, JSON report, ARM mixer, PCM buffer layout,
   clocks and DMA use. Explain the synthetic isolation, continuity,
   stereo/mono, guard, stop and deadline checks. Record previous measured
   results only as prior emulator evidence. Keep actual game audio,
   combined frame load, input latency and physical output unverified.
2. Document the stereo decision rule in AGENTS.md, including testing both
   settings paths in both games if mono ever becomes necessary. Do not
   recommend removing stereo based on this isolated test. No edits to
   gameplay, settings, ledger, build, hardware guide or policy. Shared
   gates only; no need to regenerate test data.
3. Refresh the coverage table and troubleshooting section in
   `docs/port-inventory.md` for `check_live` and `field-check`. Use the
   latest verified PROGRESS evidence; read `tools/port/check_live.py`,
   `check_field.py`, `onett_art.py` and `scene_checks.py`. Separate
   per-link synthetic inputs, direct live JSR/JSL comparisons, persistent
   ring comparisons and mGBA images. Keep prior milestones historical.
   Explain how to read a linked divergence vs an isolated probe mismatch,
   and why a door argument match does not certify a destination.

**Result:** Docs-only (`docs/port-inventory.md`, `docs/collection-checklist.md`, this slot only; no code/Makefile/ledger/PROGRESS/generated files/gameplay/settings/hardware-guide/policy/AGENTS.md edits). (1) Added isolated native audio budget probe section (both docs): command `make collection-audio-check` -> `build/native/audio-probe.json` (`python3 -m tools.port.check_audio`, needs `build/test.so`/ARM toolchain). Documented ARM mixer `eb_pcm_mix` (IWRAM ARM, noinline, 8 EWRAM 16.16 voices, 304-sample frames), `eb_pcm_frame_t` layout (`left/right[304+32]` int8, 4-byte aligned, EWRAM) and static mix accumulators. Clocks/DMA: Timer 0 `-924`/start (304*924=280,896-cycle field), DMA1 FIFO A / DMA2 FIFO B (`0xb6400004`), swap clears FIFO DMA enables, start waits VCOUNT==175 (20 samples after VBlank) before Timer 0; Timer 2/3 cascade measures mix cycles. Explained synthetic isolation (deterministic LCG noise only; isolated cart, not linked), continuity (frame+1, 548/552 pairs, 64*FRAME/512 total), stereo/mono (left/right/stereo/mono modes; unused-side silence, separation, mono averages before clip + FIFO A to both speakers), guard bytes (`0x7f` after 304 samples), stop (DMA1/2 high bits, Timer 0 run bit, output silent), deadline (`late` when >=280,896 cycles, must be zero). Recorded prior emulator-only PROGRESS evidence: 64 measured fields/mode, 35,112 resampled output pairs, peak stereo 105,563 cycles (37.6%), mono 88,893 (31.6%), no missed deadlines in that isolated workload. Actual game audio/music/SFX/SPC, combined gameplay/rendering load, input latency under audio+gameplay load, and physical GBA/cart output/timing remain unverified; neither title plays audio. (2) Documented stereo decision rule per AGENTS.md in both docs (preserve stereo+mono while stereo fits budget; if measured gameplay load breaks frame pacing/input response/continuous audio use mono only for collection and update both games' initial setup + existing-file settings together, then test forward/back navigation, existing save compatibility, both output channels, timing improvement). Did not recommend removing stereo based on this isolated test; no AGENTS.md/policy/setting-code edits. (3) Refreshed `docs/port-inventory.md` automatic-comparison table/checklist (and checklist failure-diagnosis) for `check_live` + `field-check`: added `check_live` (`live-calls.json`, direct live JSR/JSL caller/return comparisons from real routes, M/X/DBR/PBR/binary mode + D/S checks) and separated per-link synthetic/generated inputs (`field-check`), direct live JSR/JSL comparisons (`check_live`), persistent ring/event-state comparisons (`OpeningEvents`/`event_trace` 36-byte field records, same ticks as pixels), and mGBA image replays. Explained linked divergence vs isolated test-only probe mismatch and that persistent-ring/event-field mismatches are queue/door/flag/trace continuity failures. Stated door/map-object argument match certifies lookup/dispatch input only, not destination/script execution. Coverage numbers kept to latest verified PROGRESS evidence (including 27,104 field cases/link, live 1,377/1,440 + 154/1,955 then 1,378/1,487 + 154/1,960 isolated probe calls, 891/595 consecutive event fields, 1,455/1,410 image comparisons) marked as prior/not rerun. Gates: `make` PASS, `make -C port contracts` PASS, `git diff --check` PASS. No hardware/emulator/audio regeneration runs.

### Previous iceman assignment — automatic comparison diagnosis

**Status:** DONE

**Goal:** Document how to diagnose a failed automatic comparison. Edit
only `docs/port-inventory.md`, `docs/collection-checklist.md` and this slot.
Read current `AGENTS.md`, `README.md`, `Makefile`, `tools/port/{recompile,native_leaf,compile_field,routine_probe,check_field,fidelity}.py`.

1. Map the compiler, field bindings, SNES9x host harness, Thumb probes,
   linked-cartridge checks and frame replays to their commands and local
   reports. Separate automatically discovered test-only routines from
   linked gameplay, and map-object lookup from destination/script execution.
2. Give a short failure checklist covering hashes, title, routine or first
   divergent tick, equivalent inputs, crop/timing exceptions and rerun.
   Never suggest loosening tolerances or using GBA output as a reference.
   Record only demonstrated coverage from PROGRESS. No new measurements,
   release claims, generated files, code or ledger edits. Run shared gates.

**Result:** Docs-only (`docs/port-inventory.md`, `docs/collection-checklist.md`, this slot only; no code/Makefile/ledger/PROGRESS/generated-file edits). (1) Added `Automatic comparison and failure diagnosis (host-only)` to `docs/port-inventory.md` mapping components to commands/reports: `make collection-recompile` / `tools/port/recompile.py` + `native_leaf.py` -> `build/native/recompile.json` (+ `*-routines.*`) for automatic M16/X16 leaf discovery/lowering/Thumb-vs-SNES9x A comparisons (361 A/X pairs per routine, harness-supplied isolated entry state; test-only, no gameplay caller contract/live flag outputs; excluded direct targets remain outside automatic selection). `compile_field.py` -> `build/native/eb_field.h` / `field-build.json` for shared normal-walk direction/collision (`$C0:404F`/`$C0:54C9`) and per-patch `$D0:0000` sector map-object packing (cartridge links use native Thumb; host baseline keeps small equivalents). `routine_probe.py` `source_calls` as SNES9x host harness (in-memory reset shim, DBR=$7E/D=$1D00, binary arithmetic, rebuilt SFC via `tools.emu.frontend.Emulator`; isolated ABI only). `make -C port field-check` / `check_field.py` + `routine_probe.Cartridge` -> `build/native/field-check.json` for linked-payload verification and Thumb `eb_walk_direction`/`eb_field_surface`/`eb_map_object` comparisons on both linked ROMs (`menu-cart`/`menu-probe`); explicitly separated map-object lookup (type/argument, door hit is lookup result) from destination/script execution. Frame replays via `fidelity.py`/`scene_checks.py`/`check_menu_probe.py`/`check_launcher_art.py` -> `menu-probe.fidelity.json`, `menu-cart.fidelity.json` (`*.fidelity.diff.png` on mismatch), `scene-assets.json` refs under `build/native/ebbr/` and `build/native/ebgsb/`; `collection-check` runs recompile/unit/host+Thumb/scene capture-reuse/field/menu-probe/launcher-art; `collection-patch-check` writes `patch-check.fidelity.json` (temp dev BPS round trip, requires actual clean US source). (2) Added short failure-diagnosis checklists (inventory + checklist) covering hashes/title, routine or first divergent tick, equivalent inputs, crop/timing exceptions (`8,32,248,192`; only Beginnings additive roll 1-step channel difference; `beginnings_roll` A on first 3 sync frames waiting for `DISPCNT==0x700` then source intro timing deltas), narrow rerun then gate rerun (`REFRESH=1` only for intentional capture/reference input changes). Explicitly forbids loosening tolerances, adjacent-frame search, or using GBA output as reference; missing/unsupported input fails closed as untested/blocked. Demonstrated coverage recorded from PROGRESS only (not rerun): automatic leaves `$C0:0434` (both) / `$F8:E29C` (EBBR only), 361 A/X pairs per routine, large excluded direct-target sets and 33 disassembly issues per game (test-only); `collection-check` passed 58 unit tests and 19,884 direct comparisons per linked cartridge (EBBR 32 pad, 4,096 ring cells, 1,870 objects/1,016 doors, 3,838 misses; EBGSB 32, 4,096, 2,080/1,072, 3,840); frame replays 1,450 standalone / 1,405 probe mGBA comparisons with all 1,219 EBBR and 183 EBGSB reference images on each link; only Beginnings additive roll color allowance. Gates: `make` PASS, `make -C port contracts` PASS, `git diff --check` PASS. Gaps/limits: docs-only; no new measurements/hardware runs; physical hardware, gameplay save/resume, audio, and full-game translation remain unverified/unimplemented per PROGRESS.

### Previous iceman assignment — SuperCard test matrix

**Status:** DONE

**Goal:** Write a short physical SuperCard test matrix and correct the
DMA wording in your previous inventory. Edit only `docs/collection-checklist.md`,
`docs/port-inventory.md` and this slot. Read `hardware-test/README.md`,
`tools/port/{hardware_test,check_launcher_art}.py`, `port/gba/eb_lamp_battle.c`
and latest verified `PROGRESS.md`. No ROMs or new measurements.

1. Include compact vs padded, auto-patch off/on, trimming off, firmware
   version, save type, last visible boot screen, selector preference after
   a power cycle. Mark results untested except the user-reported compact
   auto-patching issue. Never claim padding guarantees a hardware pass.
   Distinguish the unmodified input digest from loader-modified output.
2. Correct any “fixed-source” description of the wave DMA: the EWRAM
   source **increments**, the BG2VOFS destination is fixed. Document
   only the latest verified target-window functionality, if recorded,
   and preserve earlier milestones as historical. Keep this concise.
   Run shared gates. Preserve prior notes.

**Result:** Docs-only (`docs/collection-checklist.md`, `docs/port-inventory.md`, this slot only; no ROMs/hardware-test files/build rules/code/ledger/PROGRESS edits). (1) Added concise “SuperCard physical test matrix (HT1)” to checklist with compact vs padded unmodified-input rows (TEBC-HT1 SHA-256 `744506df...ab4d`, HT1-16M SHA-256 `cf60d856...3506` from existing `hardware-test/*.sha256`), auto-patch off/on, trimming off, firmware version, save type (SRAM 32 KiB/256 Kbit), last visible boot screen, selector preference after power cycle, and loader-modified-output-digest row. All marked NOT TESTED except user-reported compact+auto-patch-on boot failure (insufficient trailing space suspected). Explicitly states no padding/hardware-pass guarantee and distinguishes unmodified input digest from loader-modified output. (2) Corrected lamp-battle DMA wording in `port-inventory.md`: HBlank-repeat DMA0 reads an incrementing EWRAM line table (`EB_PAGE_BUFFER`) and writes the fixed BG2VOFS destination (was misworded as fixed-source). Documented latest verified target-window functionality (local mGBA/host only, not hardware): from Bash or Check, A opens single-enemy target window; B restores original command, fresh B exits; no attack resolution/Check result/full fights/scripts/actions/audio/gameplay saves. Earlier milestones preserved as historical context in PROGRESS/docs. Tests/gates: `make` PASS, `make -C port contracts` PASS, `git diff --check` PASS. Gaps/limits: no physical hardware/SuperCard boot/power-cycle/save evidence; no new measurements; no ROMs inspected; target-window/audio/fight outcomes still unimplemented.

### Previous iceman assignment — HT1 battle documentation

**Status:** DONE

**Goal:** Bring the detailed test guides up to date with HT1. Docs only.
Read `hardware-test/README.md`, the latest verified `PROGRESS.md`,
`tools/port/{hardware_test,lamp_battle,scene_checks,check_file_menu}.py`
and `port/gba/{eb_intro_video,eb_lamp_battle}.c`. Edit only this slot,
`docs/collection-intros.md`, `docs/port-inventory.md` and
`docs/collection-checklist.md`. Preserve the previous result below.

1. Replace stale current claims that the swirl returns directly to preview.
   Explain the GBA viewport, live player name and counters, animated wave,
   six-command D-pad navigation and B exit. Command execution, full fights,
   audio and gameplay saves remain gaps. Cite only recorded results; do not
   imply a test on physical hardware. Link the local hardware test guide.
2. Correct the inventory's EBGSB-only dequeue wording and `eb_intro_video`
   signature. Include the new battle source, DMA0 lifetime and shared color
   helper. Keep the +200 and +220 traces and per-game coverage distinct.
3. Check links and examples against `Makefile`. Run shared gates only.
   No ROMs, hardware-test files, build rules, code, ledger or progress edits.

**Result:** Docs-only (no code/ledger/Makefile/hardware-test files/ROMs/generated files). Updated `docs/collection-intros.md`, `docs/port-inventory.md`, `docs/collection-checklist.md` and this slot; preserved the previous result below.
- Task 1: replaced stale "swirl returns directly to preview after black load interval / no battle UI/logic" claims. Documented current recorded HT1/collection-check milestone boundary: Haunted Lamp swirl leads into the first battle command window (local mGBA/host evidence only, not physical hardware). Notes now state the GBA viewport keeps 1:1 text/enemy/counter pixels (48 source lines at y=7, 48 at y=95, 64 at y=151, 143 on command entry; cropped 8 px left), live player name + HP/PP counters, animated wave, six-command D-pad navigation (source command graph, not 3x2), and `B` exit to the development preview. Command execution, full fights, battle scripts/actions, audio, and gameplay saves remain gaps. Linked local hardware test guide (`../hardware-test/README.md`).
- Task 2: corrected `eb_intro_video` signature to `void eb_intro_video(eb_intro_t *intro, const uint8_t *name, const eb_member_t *leader);`. Replaced stale "EBGSB cold-map only (not EBBR)" dequeue wording with both verified intro projections: EBBR post-roll kind-8/`$F3:FFA6` cold queue projection and EBGSB cold-map kind-8/`$C5:E70B` projection (guards/no-write behavior unchanged). Kept +220 naming/RNG vs +200 artwork review clocks distinct (+705/+706 traced schedule evidence, not a general timer model) and kept per-game coverage distinct. Added `port/gba/eb_lamp_battle.c` inventory section (`eb_lamp_battle`, `$C0:AF24` `ebbr_lamp_wave` lifted), documented DMA0 lifetime (HBlank-repeat fixed-source BG2VOFS from EWRAM line table, `IO(0xba)` cleared after VBlank each frame) and shared `rounded_color` helper in `eb_video.h`.
- Task 3: checked doc links/CLI examples against existing targets (`make collection-hardware-test`, `make -C port contracts/menu-check/reset-thumb-check/menu-probe-check`, `make collection-check`/`collection-patch-check` present in Makefile); no ROMs/hardware-test files/build rules/code/ledger/PROGRESS edits.
- Tests/gates: `make` PASS. `make -C port contracts` PASS. `git diff --check` PASS.
- Gaps/limits: docs reflect recorded local mGBA/host milestones only; no physical hardware boot/timing/audio/power-cycle/save claim. No gameplay-save, command-execution, full-fight, or general script-engine claim added.

### Previous iceman assignment — input and preview docs

**Status:** DONE

**Goal:** Reconcile current user-facing build and gameplay documentation.
Edit only `README.md`, `docs/collection-checklist.md`, `docs/collection-intros.md`
and this slot. Read latest `PROGRESS.md`, `tools/port/collection_source.py`,
`tools/port/{scene_checks,check_launcher_art,check_menu_probe}.py`,
`port/gba/eb_intro_video.c`, `Makefile` and `port/Makefile`.

1. Distinguish the now-verified clean US **input** → two patches → two
   byte-exact Asar rebuilds from reuse of cached patch outputs and the
   still-unreleased single BPS. Include size/CRC, local default paths and
   override syntax. No archive passwords, download instructions or ROMs.
2. Refresh manual smoke steps, coverage counts and remaining gameplay
   limits for both titles using the latest verified milestones. Keep earlier
   evidence historical. Distinguish field movement from scripts, exits and
   gameplay saves. Do not credit pending work or assume mirrored rooms.
   Check `$F3:FFA6` vs `$C5:E70B` in `port/eb_intro.c` and
   `tools/port/check_file_menu.py`. Correct the now-stale "EBGSB only"
   dequeue description, including the new EBBR post-roll guards and the
   +220 vs +200 review clocks; distinguish verified projection from script
   interpretation. Include the EBBR room preview file and any subsequently
   verified door work in the appropriate manual steps. Cover the verified
   swirl and explain what happens after the blackout in the latest build.
3. Read `tools/port/collection_delta.py`; document `make collection-patch-check`,
   its temporary output and `build/native/patch-check.fidelity.json`.
   The existing reader is separate from the new encoder, not an external
   clean-room patcher. Do not publish any generated data or claim release.
4. Check links and CLI examples. Run `python3 -m unittest tools.port.test_collection_source
   tools.port.test_fidelity` plus shared gates. No ledger or code edits.

**Result:** Docs-only (no code/ledger/Makefile/generated files). Updated `README.md`, `docs/collection-checklist.md`, `docs/collection-intros.md`.
- Task 1: clarified clean US input `EarthBound (USA).sfc` (3,145,728 B, CRC32 `DC9BB451`) + `build/Patches070326.zip` (overrides `EARTHBOUND`, `TEBC_PATCHES`) → two BPS patches → two byte-exact Asar rebuilds (`build/01 EBBR.sfc` `51BC901B`, `build/02 EBGSB.sfc` `F096A9AD`); distinguished explicit-source rebuild/write from checksum-verified cached-output reuse when source absent; kept final single BPS unreleased/separate from dev flow.
- Task 2: checked `port/eb_intro.c` (EBBR post-roll guard takes kind 8/script `0xF3FFA6` at `scroll_y==30*32`/`scroll==0`; EBGSB cold-map takes kind 8/script `0xC5E70B` before `1F EB FF 06`) and `tools/port/check_file_menu.py` (no `$F3:FFA6`/`$C5:E70B` string; no stale claim added). Replaced stale "EBGSB only dequeue" with both verified dequeue projections, +220 naming/RNG vs +200 artwork review clocks (+705/+706 dequeue schedule evidence), and projection-vs-script interpretation. Refreshed manual smoke/limits: EBBR now reaches roll/time caption/room preview, specialized door/lamp approach + verified swirl display transition then returns to development preview after black load interval (no battle UI/logic/audio/gameplay save); EBGSB remains specialized bedroom/upstairs movement (not general exits/scripts/saves). Kept earlier milestones historical.
- Task 3: documented `make collection-patch-check` (requires actual clean US source), temporary dev-only BPS/applied-file round trip via `tools/port/collection_delta.py`, existing `collection.prepare.apply` reader separate from new encoder (not external clean-room patcher), and report `build/native/patch-check.fidelity.json`; no release artifact/published data claimed.
- Task 4: relative links resolved in edited docs (quick local check: missing=0). CLI examples kept to existing targets/names.
- Tests/gates: `python3 -m unittest tools.port.test_collection_source tools.port.test_fidelity` PASS (25 tests, 0.228s; expected "Using previously prepared US patch outputs..." lines). `make` PASS. `make -C port contracts` PASS. `git diff --check` PASS.
- Gaps/limits: QUEUED.md left unstaged because inherited uncommitted QUEUED.md change (deepseek section marked IN PROGRESS) is mixed with this slot; staging only my hunk is not safely isolatable here. `docs/port-inventory.md` still contains stale "EBGSB cold-map only (not EBBR)" dequeue wording but was out of scope for this assignment (edit boundary). No hardware/power-cycle/whole-game/audio/gameplay-save claims added.

## Previous queue — Thumb and playback QA (archived)

### deepseek

**Status:** DONE

**Goal:** Verify your guarded EBGSB queue helper directly on compiled Thumb,
not just indirectly via `eb_intro_loaded`. Edit only `tools/port/check_reset_thumb.py`
and this slot. Read `port/eb_intro.[ch]`, `tools/port/hal_smoke.c` (`check_queue_take`),
`Queue` in `tools/port/check_file_menu.py` and ledger `$C0:75DD` M16/X16
DBR=$7E PBR=$C0. No new CPU contract or game behavior.

1. Before the existing walking tests, use `cpu`, `call` and `RAM` to exercise
   `eb_queue_take` in isolation for all four read slots and pending=0/1.
   Seed distinct banked scripts and kinds. Compare the full 32-byte queue
   and sentinel bytes either side on each success, including slot 3 wrap.
2. Exercise read>=4 (4 and $FFFF), null, empty ring, wrong kind and full
   script mismatch including bank only and top byte only. Assert native 0
   and zero queue/canary mutations; check no SRAM writes across the matrix.
   Include one valid dequeue after a rejection without resetting the queue.
3. Keep the existing reset/intro coverage. Run `make -C port reset-thumb-check
   menu-check` and shared gates. Report case counts and limits.

**Result:** Added an isolated compiled-Thumb `eb_queue_take` matrix at the start of `main()` in `tools/port/check_reset_thumb.py` (only source file edited). 9 successes: all four read slots × pending 0/1 with distinct kinds and full banked scripts, including read=3→0 wrap, plus one valid dequeue after a rejection without reseeding the ring. 32 rejections: read=4 and `$FFFF` with distinct/equal write, null pointer, empty ring at each read, wrong kind at each read, low/mid/bank/top script byte mismatches at each read, explicit `$C5:E70B`→`$C6:E70B` bank-only change, and the pre-recovery wrong kind. Every case compared the full 32-byte queue plus 8-byte canaries either side; rejections asserted native 0 and zero queue/canary mutation; no SRAM writes observed across the matrix. Existing reset/intro/walking coverage preserved. PASS: `make -C port reset-thumb-check menu-check` (eb_queue_take 9 success/32 rejection; existing menu-check outputs, including 696 map decisions), `make`, `make -C port contracts`, `git diff --check`. Limit: synthetic Unicorn-hosted Thumb coverage only; no hardware or new CPU contract/game behavior.

### flint

**Status:** DONE

**Goal:** Guard the new playback interface with ROM-free tests. Edit only
`tools/port/test_fidelity.py` and this slot. Read `tools/port/scene_checks.py`,
`tools/port/fidelity.py` and the two callers `check_launcher_art.py` and
`check_menu_probe.py`. No emulator runs, production edits or CPU contracts.

1. Use `unittest.mock` to assert `Playback.advance(keys, frames)` sends
   keys once before exactly N frame calls (A for 3 then idle for 10).
   `advance(10, 0)` and negative frame counts must raise before any bus call.
2. Stub `gba_read` to stay out of Mode 0. Verify `beginnings_roll()` times
   out after 12 frames, with A only on the first three, and reads no source
   file before synchronization. No real images, ROMs or build outputs.
3. Add a synthetic route with idle, held and diagonal segments; compare the
   input order/ticks reported by `Route.capture` and `Fidelity.replay`
   using mocks + temporary images. Cover wrong title folder on capture.
   Run `python3 -m unittest -v tools.port.test_fidelity` and shared gates.

**Result:** Added ROM-free mock coverage in `tools/port/test_fidelity.py` (only file edited plus this slot). New `PlaybackTests`: `advance(1, 3)` sends A once (`gba_keys` called once with 1) before exactly 3 `gba_frame` calls, then `advance(0, 10)` sends idle (keys 0) before 10 frame calls; `advance(10, 0)` and negative frame counts raise `ValueError` before any bus call. `beginnings_roll()` with `gba_read` stubbed to stay out of Mode 0 (returns 0) times out after 12 frames (12 frame calls; keys 1,1,1 then 0×9) with `ValueError: Beginnings intro did not start` and no `checks.reference` call (no source file read before synchronization). New `SceneTests.test_route_capture_and_replay_agreement`: synthetic route `((2,"a"),(4,""),(1,"right+left"),(2,"b"))` with samples (2,6); wrong title folder on capture raises `wrong source title`; `Route.capture` with a mocked emulator steps through the route order (a,a,idle×4,right+left,b,b) and saves mock crop images only at sample ticks (rect (8,32,248,192)); `Fidelity.replay` advance args match `(keys, 1)` per step; temporary black 240×160 reference images registered in the manifest and compared via mocks (black vs black). Tests: `python3 -m unittest -v tools.port.test_fidelity` PASS (10 tests, 0 skips). Shared gates: `make` PASS, `make -C port contracts` PASS, `git diff --check` PASS. Limitation: synthetic mock coverage only; no emulator/hardware/ROM runs, no production, ledger or Makefile edits.

### iceman

**Status:** DONE

**Goal:** Reconcile the test coverage inventory after the standalone repair.
Edit only `docs/collection-intros.md`, `docs/port-inventory.md`,
`docs/collection-checklist.md` and this slot. Read latest `PROGRESS.md`,
`tools/port/{scene_checks,check_launcher_art,check_menu_probe,onett_art}.py`
and `port/eb_intro.[ch]`. No code, policy, ledger or generated-file edits.

1. Document `eb_queue_take` under `$C0:75DD` M16/X16 DBR=$7E PBR=$C0,
   including its native guards and EBGSB cold-only scope. Do not claim
   EBBR uses that path. Keep historical results clearly historical.
2. Correct current scripted room count from the actual `len(ROOM_SAMPLES)`
   (19, not 18). Distinguish standalone vs synthetic, comparisons vs
   unique PNGs, and B-cancellation vs saving. Describe the shared
   `Playback.advance(keys, frames)` order and current standalone coverage
   from the recorded milestone, not the old aborted run.
3. Verify relative links, check current CLI examples and run
   `python3 -m unittest tools.port.test_fidelity` plus shared gates.
   If any code has advanced since this assignment, use verified evidence.

**Result:** Docs-only reconciliation in `docs/collection-intros.md`, `docs/port-inventory.md`, `docs/collection-checklist.md` (only these docs + this slot edited). Documented `eb_queue_take` at `$C0:75DD` M16/X16 DBR=$7E PBR=$C0 (EBGSB cold-map only, not EBBR): native guards reject null/`read>=4`/empty `read==write`/kind or full-32-bit-script mismatch (including bank byte) with no writes; success clears `pending`, sets `current=kinds[read]`, advances `read=(read+1)&3`, leaves slots/write unchanged and does not test pending; `eb_intro_loaded` uses it only for the verified cold-map `kind==8`/`script==0xC5E70B`/flag-18-clear case before setting flags 469/11 and resume. Corrected scripted room count to 19 (`len(ROOM_SAMPLES)`) and kept 131 walk/return (93+38) + 8 door samples. Distinguished synthetic `menu-probe.gba` fixture (injected SRAM/seed/growth; restart carries SRAM bus snapshot only) vs standalone `menu-cart` button-only check (no overlay/injected save), frame comparisons vs unique PNGs, and B navigation/cancellation vs save-affecting copy/erase/setup confirmation. Described shared `Playback.advance(keys, frames)` order (press keys once, then advance exactly N frames; `frames<=0` raises) and `beginnings_roll()` sync (A on first 3 frames only, wait for `DISPCNT==0x700` within 12). Recorded standalone milestone (not earlier aborted standalone EBBR run): EBBR six globe phases/loop, 29 roll refs (835 one-step pixels), unchanged review SRAM, B-back selector return, 18-frame swap, EBGSB setup without touching EBBR partition, EBGSB title/bedroom/landing/return, unchanged SRAM from review through return; 50 standalone frame comparisons. Probe recorded milestone: 221 comparisons covering all 218 generated PNGs plus live EBGSB name substitution; both synthetic restart checks passed. Historical partial `efc3eb7` smoke kept as historical. Verified relative links/CLI names unchanged (`python3 -m unittest tools.port.test_fidelity`, `make -C port menu-probe-check`/`launcher-art-check`/`menu-cart`/`contracts`). Tests: `python3 -m unittest tools.port.test_fidelity` PASS (10 tests). Shared gates: `make` PASS, `make -C port contracts` PASS, `git diff --check` PASS. No code/policy/ledger/generated-file edits; no hardware claims.

## Previous queue — standalone QA (archived)

### deepseek

**Status:** DONE

Read `port/eb_intro.[ch]`, `tools/port/check_file_menu.py` (`trace_foreground`), ledger and smoke tests. Edit only `port/eb_intro.[ch]`, `tools/port/hal_smoke.c` and this slot.
1. Extract `uint32_t eb_queue_take(eb_event_queue_t *queue, uint16_t kind, uint32_t script)` from existing **EBGSB cold path only** (`$C0:75DD`, M16/X16 DBR=$7E PBR=$C0). Keep SRC and flag comments. Native guard: reject null, read>=4, read==write or kind/script mismatch with no writes. On success clear pending, set current=kinds[read], read=(read+1)&3, return native status 1. Don't clear slots, test pending or advance write.
2. Use in `eb_intro_loaded` after phase/flag-18 checks for kind 8, script `$C5:E70B`; preserve flag updates and continuation. No struct, enum or ledger changes.
3. ROM-free tests: four read positions including wrap, script bank mismatch, kind mismatch, empty, invalid read, null; check all unaffected fields. Run `make -C port menu-check reset-thumb-check menu-probe-check` and shared gates.

**Result:** Added `eb_queue_take` (`$C0:75DD` M16/X16 DBR=$7E PBR=$C0) in `port/eb_intro.{c,h}` with guards for null, read>=4, read==write, kind mismatch and full script (including bank byte) mismatch and no writes on reject; success clears pending, sets current=kinds[read], advances read=(slot+1)&3, leaves slots/write unchanged and returns native status 1 (pending not tested). `eb_intro_loaded` keeps phase/flag-18 checks, calls `eb_queue_take(q, 8, 0xc5e70b)`, preserves flags 469/11 and the `scripts[slot]+6` resume; no struct, enum or ledger change. `tools/port/hal_smoke.c` `check_queue_take`: 8 successes across all four read positions with wrap and pending 0/1, kind/low/bank/extra-high script mismatches (incl. explicit `$C6:E70B` vs `$C5:E70B`), empty ring at each read, invalid reads 4/5/$FFFF with distinct and equal write, and null; every success and rejection compares the full queue byte-for-byte. PASS: `make`, `make -C port contracts`, `git diff --check`, `make -C port menu-check reset-thumb-check menu-probe-check` (menu-probe 221 comparisons, EBBR 35/35, EBGSB 183/183). Limitation: synthetic host/Thumb coverage only; EBGSB cold-map path only, no general event handler or new entry contract. Commit `fad8cf3` (code/tests only). QUEUED.md left unstaged: inherited uncommitted rewrite mixes all worker sections, so only this slot's hunk cannot be staged against HEAD.

### flint

**Status:** DONE

Add standalone **EBBR** button-only replay. Edit only `tools/port/check_launcher_art.py` and this slot. Read `tools/port/{fidelity,check_menu_probe}.py`, `port/gba/eb_{launcher,menu_probe}.c`, `port/eb_file_menu.c`. Host-only.
1. Before swapping to EBGSB, confirm cartridge 0, `checks.select("ebbr")`, verify six animated title phases, enter first empty slot/default setup and Up/A/Start for five Don't Care fields (0,1,2,3,5).
2. Match probe `intro()` synchronization to DISPCNT=0x700. Use `checks.reference("intro-timing.txt")`, `picture` and `checks.check("ebbr-roll", ...)` for all 29 lines. Check unchanged full SRAM from review through preview. B back through review/naming (probe cancellation), file menu and selector; release keys. Preserve original swap, EBGSB selection, route and report. No injection, ROM edits, second gba_open, relaxed tests or shared title oracles.
3. Run `make -C port launcher-art-check`, `make collection-check` and shared gates. Report each title separately.

**Result:** Added a standalone EBBR button-only replay to `tools/port/check_launcher_art.py` (only file edited plus this slot). It runs before the EBGSB swap: after the cartridge-0 choice checks, it presses the confirm key, calls `checks.select("ebbr")`, verifies the title via the probe `title_screen` pattern (six `beginnings-title-*` phase images at ticks 0,10,...,60), then `press(8)`+`advance(40)`, four `press(1)` (first empty slot/default setup), five `(Up, Don't Care, accept)` cycles for the Don't Care fields (0,1,2,3,5), snapshots full SRAM, matches the probe `intro()` synchronization to DISPCNT=0x700 and checks all 29 `ebbr-roll` lines against `intro-ref-1..29` from `intro-timing.txt`; the EBGSB swap block is preserved verbatim. PASS: `make`, `make -C port contracts`, `git diff --check`. FAIL: `make -C port launcher-art-check` and `make collection-check` abort at `ebbr-title frame 10: pixel mismatch` (box (126,28,174,73)): the standalone cartridge's EBBR title stays on `beginnings-title-0` for 0..60 frames (phase probe: k=0,10,...,60 all match phase 0), so the six-phase sequence cannot be verified there; the intro was never reached (no `intro-ref-*` matched within 4000 frames after the sync), so the roll lines and the EBBR setup/intro frame accounting are unverified. Open gaps: EBBR six title phases, roll 29 lines, B back through review/naming, file menu and selector; EBGSB route unverified because the run aborts earlier.

### iceman

**Status:** DONE

Edit only `docs/port-inventory.md`, `docs/collection-intros.md` and this slot. Read `port/gba/eb_video.h`, its three callers, `tools/port/{menu_probe,fidelity,check_menu_probe,onett_art,test_fidelity}.py`.
1. Map shared DMA3 widths/guards, RAM-backed fill, VBlank/scratch, IWRAM glyph loop and Onett display gates; no hardware claims.
2. Document adding a route from matching state, input segments/relative ticks, per-title patch hashes and reference directories, `checks.select`, cross-game rejection, diagnostics and cache refresh. Update stale counts; don't assume pending changes.
3. Check links and CLI names; run `python3 -m unittest tools.port.test_fidelity` and shared gates.

**Result:** Docs only (`docs/port-inventory.md`, `docs/collection-intros.md`). Mapped `port/gba/eb_video.h` shared helpers (DMA3 immediate write/2 nops, `copy16` zero-count/16-bit-halfword guard, `fill16` RAM-backed volatile fixed-source + `0x01000000|count` zero-count guard, VCOUNT `eb_vblank`, `eb_blackout`) and the three callers: `eb_launcher.c` (LOAD/copy16 + vblank/blackout only), `eb_menu_probe.c` (EWRAM `EB_PAGE_BUFFER` Mode 4 byte composition + 9600-word DMA3 page publish/flip, fill16/copy16), `eb_intro_video.c` (`EB_PAGE_BUFFER` caption scratch, IWRAM `noinline,long_call` `caption_char` glyph loop clipped to 240-wide scratch, B/wait_frame and DISPCNT/phase/bg-id/room-door display gates). Added host-only fidelity route/tooling notes: `Route` segments/ticks/samples, matching-state route addition, per-title reference dirs + patch SHA-256 manifest binding, `checks.select`, cross-game/live-reference rejection, `verify_coverage` stale/uncompared detection, diff/JSON diagnostics (EBBR roll-only 1-step tolerance), scene-assets cache refresh inputs, and CLI names (`python3 -m unittest tools.port.test_fidelity`, `make -C port menu-probe-check`/`launcher-art-check`/`menu-cart`/`contracts`, internal `check_menu_probe.py --restart`). Fixed stale room counts to code-evidenced `ROOM_SAMPLES`/`WALK`/`RETURN`/`DOORS` (18 scripted room + 131 walking/return + 8 door samples). No hardware claims, no ledger/PROGRESS/Makefile/code/media changes. Tests: `python3 -m unittest tools.port.test_fidelity` PASS (6 tests). Shared gates: `make` PASS, `make -C port contracts` PASS, `git diff --check` PASS. Gap: QUEUED.md left unstaged because inherited uncommitted QUEUED.md rewrite mixes other worker sections; only my slot/docs were edited.

## Prior results (consolidated; do not rerun)

### deepseek

**Status:** DONE

**Goal (done):** ROM-free queue/event/walking regressions in `tools/port/hal_smoke.c` only.
**Result:** Added `check_event_queue` (9 calls: suppressions, ring wrap/overwrite, pending/read/current/bytes verified), `check_walk_direction` (192 mask cases), `check_walk_step_clear` (76 cases incl. carry/borrow), `check_walk_guards` (39 cases). `make`, `make -C port menu-check reset-thumb-check`, `make -C port contracts`, `git diff --check` PASS. No impl/ledger/Makefile/media changes. Gap: blocked-case uniform 0xc0 ring not covered; synthetic host checks only.

### flint

**Status:** DONE

**Goal (done):** Host `unittest` guard for collection source/cache inputs (`tools/port/test_collection_source.py` only).
**Result:** 15 tests (wrong length/CRC/headered source, missing EARTHBOUND, malformed BPS header/checksum/source/target metadata, wrong cached output, second-patch failure leaves first output unchanged, selector cache truncation/same-size corruption/no-donor/missing, optional verified-cache slices+CRC `0x80198ff0`). `python3 -m unittest -v tools.port.test_collection_source` PASS (15, 0 skips); `make -C port launcher-art-check`, `make`, `make -C port contracts`, `git diff --check` PASS.

### iceman

**Status:** DONE

**Goal (done):** Bring preview docs in line with independent standalone link (`docs/collection-intros.md`, `docs/collection-checklist.md`, `docs/port-inventory.md`, this slot only).
**Result:** Documented standalone flow (3 auto timed cards, selector Up/Down+A/Start, direct title+A/Start, B return paths), mapped CRT/linker/startup/art-cache/preferences/test-only probe fixture, distinguished Mother 1+2 graphics import from ROM/runtime base, documented US source vs cached outputs and final BPS outstanding. Reconciled gaps (hardware/timing/audio/SRAM/power-cycle unverified). No new pass claims; dirty-rebase `menu-probe-check` Onett timing blocker remains per PROGRESS. `make`, `make -C port contracts`, `git diff --check` PASS. Commit `7989098`.

## Archived assignments (completed; do not rerun)

- deepseek `cb606df`: extracted `eb_intro_set_flag` (`$C2:165E` M16/X16 DBR=$7E PBR=$C2), replaced prepare/start/loaded 11/383/469/11 writes, added hal_smoke guards. PASS: make/contracts/menu-check/reset-thumb-check/menu-probe-check.
- flint (verified by Astra): Onett base-palette packing (`onett_brightness` integer scaling), 140 colors (280 B), `menu-cart.bin` 233290->225466 B, `menu-probe.bin` 232790->224958 B (-7824/-7832). Visual checks unchanged.
- iceman (doc pass): added `docs/collection-checklist.md`; linked port-inventory + `23ccb85` font-pack note in intros. PASS: make/contracts/git diff --check.
