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
- `1117d6f` flint: added synthetic `tools/port/test_audio_reference.py` + `tools/port/test_opening_scripts.py` (PCM oracle stateful-accumulator regression; opening_scripts ROM-free rejection cases). Tests/make/contracts/diff-check PASS.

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

**Result:** `tools/port/test_call_abi.py` only (plus this slot). Synthetic 64 KiB images with an explicit `$C0:0100` JSL root; host C compiled via `plan` with strict `cc -std=c11 -Wall -Wextra -Werror -fPIC -shared` and ctypes (no game bytes). Parent `$C0:0110` is a PHA private M16/X16 frame (4 bytes) that stores A at DP `$00`, seeds shared `$2000`, JSLs child `$C0:0150` (no-PHA private frame, 2 bytes), saves child return at `$2004`, reuses its DP word via `ADC $00` with the child carry, saves the sum at `$2006`, then PLD/RTL. Child recovers its actual incoming D from setup A (`incoming D - 2`, `CLC; ADC #$0002`) into DP `$00` and shared `$2002`, updates parent-seeded `$2000` with `+1`, reloads its DP word, sets X=`$1234`/Y=`$5678`, then PLD/RTL. Main test: 3 safe D values (`$0180/$1D00/$1FE0`) x 3 parent words (`$0001/$7FFF/$FFFF`) = 9 cases; asserts return A, X/Y, full N/V/Z/C after PLD (N/Z clear, C/V varied incl. carry and signed overflow), all four shared scalar stores (`$2000/$2002/$2004/$2006`), child return and scalar equal `D - $0004` (parent allocation, not a fixed probe value), and output sentinels before/after `out[]`. Second test: 9 cases reusing parent word with `LDA $00` so child C/V propagate through both PLDs exactly. Recursive two-node mutual-JSL graph rejected with `UnsupportedLeaf` (cause chain includes `recursive call`), both nodes blocked, compiled/discovered empty. PASS: `python3 -m unittest -v tools.port.test_call_abi` (3 tests, 0.139s), `make`, `make -C port contracts`, `git diff --check`. Limitations: synthetic host-only compiler/ABI coverage; no production, ledger, cartridge, emulator, hardware or gameplay claims. QUEUED.md edits left unstaged because the inherited uncommitted rewrite mixes all worker sections and only this slot's hunk cannot be isolated against HEAD; test file committed alone (`a3dd880`).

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

**Result:** `tools/port/test_native_leaf.py` only (plus this slot). Used `probe_leaf`, `bind_probe` and `lower` with `frameless=True` on synthetic bytes at synthetic `$C0:0000` extents (no ROM/source/ledger claims). New `compile_frameless`/`host_probe_leaf`/`guarded_out` fixtures reuse the existing strict `cc -std=c11 -Werror -Wall -Wextra` flags and ctypes. (1) `REP #$31; STA $2000; RTL`: 9^3 x 16 = 11,664 cases (A/X/Y over `WORDS` x all 16 incoming N/V/Z/C flag words); checks return A, X/Y, exact P (N/V/Z preserved, C cleared), bound word written from A, and independent sentinel words on both sides of `out`. `REP #$31; LDA $2000; CMP #$8000; RTS`: 11,664 cases (bound word/X/Y over `WORDS` x 16 flags, input A forced distinct from bound word); checks return A=loaded word, X/Y, P & $C3 (V preserved, C on unsigned >=, N from wrapped difference, Z on equality; incoming C ignored), bound word unchanged, sentinels intact. (2) Forward `BVS +3` inherited-V branch before any load: 9 x 16 = 144 cases exercising taken and untaken paths with full flag checks. Rejected direct-page load and store, unmatched PLD, and SEP/REP width changes in frameless leaves. (3) Frameless `BEQ +3` to final RTS and to final RTL with matching call conventions: 9 x 16 = 144 cases each (288 total), both paths with opposite incoming Z, full flags/registers/sentinels checked. Rejected RTS-body declared RTL and RTL-body declared RTS (wrong return kinds) and branch into an LDA immediate operand. `REP #$31; BCS +3; LDA #$0002; RTL` with BCS first after REP: 9 x 16 = 144 cases including incoming C=1; BCS never taken, returns 2, V preserved and N/Z/C clear. PASS: `python3 -m unittest -v tools.port.test_native_leaf` (12 tests, 1.002s), `make`, `make -C port contracts`, `git diff --check`. Limitations: synthetic host-only compiler/ABI coverage; no production/cartridge/emulator/hardware/gameplay claims or ledger edits. Commit `29d0257` (test only). QUEUED.md edit left unstaged because the inherited uncommitted rewrite mixes all worker sections, so only this slot's hunk cannot be isolated against HEAD.

### Previous deepseek results

**Latest (Astra-executed, assigned to deepseek slot):** Native-leaf synthetic host checks in `tools/port/test_native_leaf.py` only. Generated M16/X16 `BVC/BMI` and `BVS/BPL` ADC/SBC bodies (`compile_body`), plus XBA/BMI low-byte case. Independent signed-math/N/V oracle over 81 ADC + 81 SBC pairs and 13 XBA cases. Added ROM-free `CallBinding` test (STX $02, STA $04, bound JSL consumes A/local_2, LDA $04/PLD/RTS, C stub stores uint16 args into observable cells) checking arg order, exactly one call, restored A over 81 pairs. PASS: `python3 -m unittest -v tools.port.test_native_leaf` (6), `make`, `make -C port contracts`, `git diff --check`. Synthetic host coverage only; no production/cartridge/ledger changes.

**Prior completed (Astra while Deepseek unavailable):** `tools/port/check_reset_thumb.py` field ABI (`$C0:7477` M16/X16 DBR=$7E PBR=$C0, M8 return): 9 synthetic Thumb lookups + 12 guarded `eb_walk_field` steps (duplicate/edge/null/invalid/clear-blocked/door directions, ring/canaries/SRAM intact). PASS: `make -C port reset-thumb-check field-check`, `make`, contracts, `git diff --check`. No hardware.

**Older completed:** Thumb `eb_walk_to_door` native-guard coverage (4 rejection guards + due-east fractional carry) in `check_reset_thumb.py`; PASS reset-thumb-check/make/contracts/diff-check. Earlier: Thumb `eb_intro_set_flag` (`$C2:165E`) 472-ID matrix + EBBR post-roll barrier (`$C0:75DD` cold queue projection only) + lamp start/177 steps byte-identical to host C in Unicorn; PASS reset-thumb-check menu-check/make/contracts/diff-check. All synthetic host/Thumb only; no new SNES/ledger claims.

## flint

**Status:** DONE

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

**Result:** New `tools/port/test_hirom_emitter.py` only (plus this slot). Synthetic two-bank HiROM image (0x20000 bytes, explicit root $C00010, no ROMs/game bytes/emulators) covering: SEP #$20 + M8 LDA immediate (2-byte), BRA with traced label target, nonzero gaps (0xA5/0x5A), SEP #$10 + X8 LDY immediate, absolute JMP to traced target, bank-end RTS at $FFFF (last byte of bank 0), and an all-data bank 1 (0x3C fill). `SyntheticImageTests` (2) assert no trace issues, M/X widths/sizes, BRA target/label presence, linear-walk gap after BRA terminator, JMP target, bank-end instruction boundary, no bank-1 instructions, and ordered unclassified stream equals the expected nonzero gap bytes. `HiROMEmitterRebuildTests` (4, asar present at `tools/bin/asar`) rebuild flat (`source.asm`/`data.bin`) and banked (`main.asm`+`bankC0.asm`+`bankC1.asm`+`unclassified.bin`) in separate temp dirs: both rebuilt bytes exactly equal original image; both unclassified streams equal graph gaps/order; flat asm contains orgs + `BRA LC00022` + `JMP.w LC0FFF0`; banked main incsrcs bank files and all-data bank contains only org+incbin; preexisting longer `rebuilt.sfc` is truncated to exact image; flat and banked outputs agree byte-for-byte. PASS: `python3 -m unittest -v tools.port.test_hirom_emitter` (6 tests, 0.134s), `make`, `make -C port contracts`, `git diff --check`. No compiler/Makefile/real outputs/ledger edits. Limitations: synthetic host-only; no ROM/game/emulator/hardware claims.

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

**Result:** `tools/port/test_hirom_frontend.py` only (plus this slot). ROM-free synthetic-image tests for `tools.disasm.hirom.trace` with explicit roots: SEP #$20 -> M8 (LDA #$05 size 2), SEP #$10 -> X8 (LDY #$05 size 2), SEP #$10+REP #$30 -> X16 (LDY #$05 size 3), PHP/PLP restore (PHP;SEP #$10;PLP leaves LDY x=False size 3; SEP #$10;PHP;PLP keeps x=True size 2), PLP without push issue, JSL profile return mask from `earthbound_profile.RETURNS16` (target $C085B7 mask $30: callee entered M8/X8 size 2, caller resumes M16/X16 size 3; contrast without mask), indirect JMP absind/absindx and JML absindl issues, out-of-cartridge root and JMP-to-outside-target issues, overlapping instructions (second root inside a span; branch into an operand) and conflicting immediate widths at one pc (LDA immm, LDY immx) with a same-width control, byte-ownership map assertions, and `analyze` rejections (wrong size, wrong reset vector, wrong reset bytes, wrong init sha). 20 tests PASS: `python3 -m unittest -v tools.port.test_hirom_frontend` (20), `make`, `make -C port contracts`, `git diff --check`. Limitations: synthetic host-only; no production/cartridge/emulator/hardware/gameplay claims; no ledger edits.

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

**Result:** `tools/port/test_event_trace.py` only (plus this slot). Added `seed_distinct()` synthetic fixture: 4 interleaved records with distinct nonzero high/low script halves (`0x11223344/55667788/99AABBCC/DDEEFF12`) and distinct 16-bit kinds (`0x1357/2468/9ABC/DEF1`), distinct queue words, and both flag offsets seeded. `test_flip_every_projected_field_reports_first_divergence`: 2 games x 14 projected fields = 28 native-side single-bit flip cases; each asserts observer first divergence field/tick=0/keys=99/expected/actual matches fixture and count does not advance. Event-flag cases cover both offsets (EBBR `field+30`, EBGSB `field+28`). Proved unselected title's flag alone cannot affect a match (selected view still equal; other title view differs). `test_invalid_references_and_ticks_do_not_advance`: wrong-title observer reference, empty bytes, truncated (`RECORD.size-1`), overlong (`*3`), zero-length ref cases rejected as invalid; repeated tick, out-of-order tick, and beyond-last tick (`tick==length`) rejected as nonconsecutive without advancing count; observer completed after invalid attempts; fresh length-1 observer rejected beyond-last without advancing; wrong-title capture rejected; incomplete/closed capture left no file. `tools/port/test_walk_paths.py` only: `test_two_link_release_return_mismatch_without_reseed` uses two independent fake memories (`mem_a`/`mem_b`), matches first 16 inputs, flips only second link's movement return on first release (`tick=16`, `keys=0`) without changing coordinates; asserts failure at correct link digest/input mask/both result tuples (`expected=(0,0,0)`, `actual=(0,0,1)`, `link-b`); confirms neither link reseeded between inputs (`mem_write` once per link, per-route). PASS: `python3 -m unittest -v tools.port.test_event_trace` (6 tests), `python3 -m unittest -v tools.port.test_walk_paths` (4 tests), `make`, `make -C port contracts`, `git diff --check -- tools/port/test_event_trace.py tools/port/test_walk_paths.py QUEUED.md`. Limitations: synthetic host-only; no emulator/GBA/cart/production/hardware claims; no production code/ledger/build-rule changes.

### Previous flint results

**Latest (1117d6f, this slot):** Added synthetic `tools/port/test_audio_reference.py` and `tools/port/test_opening_scripts.py` only. PCM: stateful 16.16 per-voice accumulator oracle (no frame-index formula), every byte for frames 0/1/2/63 modes 1..4, silence-on-unused-side, signed conversion, negative arithmetic rounding, mono averages before quantization confirmed; saturation not demonstrated (gap noted). Opening scripts: ROM-free zeroed-bytearray/struct.pack_into rejections for wrong EBBR gate, EBGSB wrong gates/nonzero return script, malformed condition/enqueue opcodes, invalid queued target, wrong delayed effect; wait-operand-only change changes reported wait. PASS: `python3 -m unittest -v tools.port.test_audio_reference` (4), `python3 -m unittest -v tools.port.test_opening_scripts` (13), `make`, `make -C port contracts`, `git diff --check`. No probe/production/audio-file/hardware/gameplay-audio claims; Astra to wire modules into build.

**Prior completed:** `tools/port/test_field_maps.py` ROM-free map converter guards (12 tests) — synthetic 4MiB sectors, ordered decode/pack checks, boundary/invalid-case `UnsupportedLeaf` checks; PASS unit/make/contracts/diff-check. Hardware staging ROM-free tests added to `tools/port/test_fidelity.py` (synthetic resources/mocks; staging success/failure/temp-leak/report cases; 27 tests pass) but left unstaged due to inherited unrelated dirty hunks in same file. Cache/manifest validation factored in `menu_probe.py` and ROM-free tests added (`test_fidelity.py`/`test_collection_source.py`) — left unstaged for same isolation reason; PASS when run (`36 tests`, `make collection-check` evidence recorded then).

**Still needs doing (Astra/owner decision):** wire new test modules into build/CI as desired; decide whether to stage/commit earlier unstaged `test_fidelity.py`/`menu_probe.py`/`test_collection_source.py` hunks after isolating from inherited dirty work; no gameplay/audio/hardware claims.

## iceman

**Status:** DONE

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

**Result:** Updated `docs/collection-checklist.md` save section only (docs-only). Reconciled save verification into separate evidence classes: (1) cold SRAM startup replay `$EF:0B9E` through `$EF:0BF9` (`check_save_boot.py` via `check_save_replay`): 129 fresh SNES boots per title (blank fills + every bad-header/payload combination across 6 physical records) vs both linked `eb_save_startup` functions, comparing loss mask and every byte of the two 8 KiB partitions and surrounding SRAM; (2) synthetic linked transfer checks (`check_transfers.py`/`collection_report.py`): `$C08EED` copy 64 cases and `$C08F15` fill 68 cases per title, registers/guarded memory/overlapping buffers/descending byte-store order in isolated and linked code; (3) two-process standalone menu erase/copy replay (`check_save_replay.py`): six occupied synthetic slots, same logical menu actions as source (3 held + 57 released frames/key), all 32 KiB compared after every operation including selector preference records outside both 8 KiB game partitions, fresh process repeats using only retained SRAM bytes. Recorded scope: two 8 KiB SRAM partitions (16 KiB total) + selector preference bytes outside both; original `$C0:A11C` mirrored `$30:7FF0`/`$31:7FF0` maps to same byte at +`$1FF0` within selected 8 KiB partition on GBA flat SRAM bus, distinct from two 16-byte selector preference records at SRAM `0x7F00`/`0x0E007F00`. Measured results cited only from PROGRESS/passing local report `build/native/save-check.json` (not committed, not rerun): status passed; 129 cases/title/link; 492 source copies and 398 fills observed; lost-slot masks `0..7 -> 92/9/9/3/9/3/3/1`; 24 operations across two processes; retained SRAM carried over only. Explicit limits kept: no actual cartridge power-cycle retention, no gameplay progress saves, no battery health, no full-game equivalence. Checks: `make` PASS; `make -C port contracts` PASS; `git diff --check` PASS. No emulators/code/hardware/README/ledger edits. QUEUED.md remains dirty from inherited uncommitted rewrite (mixed worker sections); this slot edit left unstaged because it cannot be isolated against HEAD. Commit contains only `docs/collection-checklist.md`.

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

**Result:** Docs-only update in `docs/port-inventory.md` and `docs/collection-checklist.md` (no code/ledger/release/build-rule changes). Added shared-compiler documentation grounded in `snes_to_gba.py`/`native_calls.py`/`compile_field.py`/`check_live.py`: single-image objects vs paired development link (`--rom`/`--asm`/`--sha256`/`--require` per `python3 -m tools.port.snes_to_gba --help`; default object bundle under `build/ports/earthbound-us-dc9bb451/<input-sha256>/objects/`, host-callable not a cartridge; `--collection-dev` only for exact verified EBBR/EBGSB rebuild via `reset_contracts.verified_images()`, else fail-closed "no collection HAL for this revision; native objects only", links existing two-game dev HAL as `collection-dev/collection-dev.gba`, requires/checks generated `eb_random_draw`/`eb_bounded_roll` on actual link, replays launcher/opening in disposable save dir; not a new-hack cartridge, no reset/interrupt/indirect-call/hardware-effect handling). Explained transitive unit hash (`plan()`: `source_sha256` + `unit_sha256` over emitted code plus transitive callee `unit_sha256` values; callee/table change invalidates callers). Explained generated party binding (`compile_field.party_header()` / `snes_to_gba.collection_link()`: `$C0:8E9A/$C0:915B/$C0:9231/$C4:5F7B`, expected slots/callee set, persists `random`/`auxiliary`, both verified revisions must agree; bounded `check_party` only). Explained shared-return watch groups (`check_live.watch_batches()` reserves anchor + linked entry/return pairs under `MAXWATCH`, batches automatic probes by common epilogue/end because shared-return fallthrough does not push a new return address; linked routines take precedence over isolated probes). Distinguished automatic probes (isolated Thumb vs SNES9x, test-only/harness-supplied entry state) vs linked state checks (`field-check` synthetic/generated inputs on linked carts; `check_live` direct live JSR/JSL caller/return + persistent ring/event-state) vs end-to-end playback (mGBA exact frame/tick replay). PASS: `python3 -m tools.port.snes_to_gba --help` (examples/flags checked), `make`, `make -C port contracts`, `git diff --check`. Limitations: docs-only; no emulator/hardware rerun; no PROGRESS/ledger edits; no claim that shared compiler handles reset or that a new hack automatically gets a game cartridge.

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

**Result:** Docs-only reconciliation in `docs/port-inventory.md` and `docs/collection-checklist.md` (no code/ledger/build-rule changes). (1) Added "Native-leaf compiler/probe ABI (test-only)" distinguishing private-frame `REP #$31; PHD; [PHA;] TDC; ADC #-size; TCD; [PLA]` + PLD return from frameless `REP #$31`-only entry/return (carry cleared, N/V/Z preserved, no PLD/private DP frame). Documented probe ABI (`probe_leaf`/`bind_probe`/`out[]` layout, flags/guards), generated input coverage (`input_pairs`/`probe_cases`, EDGES+compare boundaries+bounded rectangular case, per-slot scalar sweeps, frameless incoming-flag combinations), live watch limits (`check_live.watch_batches`, `MAXWATCH`, anchor+linked entry/return pairs reserved, automatic probes batched separately), and what is actually linked (field/queue/door/filter routines linked in both dev carts; automatic leaves compiled as isolated `build/native/{ebbr,ebgsb}-routines.*` test probes, `isolated_candidates` heuristic/not verified live callers). Kept synthetic reset, live caller, and mGBA evidence distinct. (2) Reconciled `eb_intro` cold launch/dequeue against `port/eb_intro.c`: both titles explicitly documented (EBBR post-roll cold queue `kind==8 script==0xF3FFA6` when started clear/scroll_y==30*32/scroll==0; EBGSB cold-map dequeue `kind==8 script==0xC5E70B` when started clear/flag 18 clear, sets flags 469/11, records `resume=scripts[slot]+6`). No EBGSB-only cold-dequeue statement remains in those docs. Historical numbers remain marked as historical (checklist). Added automatic test discovery/reproduction commands (narrow repro first, then full gate; `REFRESH=1` only for intentional capture/reference changes). No new evidence/ledger/release claims. (3) Documented generated movement and visual walk coverage separately: `walk_paths.check_paths` (64 direction-pair routes x 18 fields/game, fresh route-local SNES state, linked Thumb direction+walk state vs SNES RAM, no screen/scripts/doors/NPCs/saves) vs `check_walk_video.py` (continuous launcher-art replay first, temporary in-memory mGBA checkpoints only, restore/reload per route, exact 240x160 cropped frame comparisons). Explained continuous button replay, temporary in-memory branches, host-only checkpoints, and full gate vs shorter launcher-art check difference. Explicitly avoided extrapolating initial-room scroll/pose timing rules to other maps. Tests: `python3 -m unittest -v tools.port.test_live` PASS (6 tests), `make` PASS, `make -C port contracts` PASS, `git diff --check` PASS. Limitations: docs-only; no emulator/hardware rerun; no PROGRESS/ledger edits; no claim that isolated probes or generated walk coverage imply whole-game/runtime/hardware correctness.

### Previous iceman results

**Latest:** Docs-only update (`docs/port-inventory.md`, `docs/collection-checklist.md`, queue slot): documented isolated native audio budget probe (`make collection-audio-check` -> `build/native/audio-probe.json`, ARM IWRAM mixer, PCM layout, DMA/timer/VCOUNT timing, continuity/stereo-mono/guard/stop/deadline checks, prior emulator-only evidence, gaps). Added AGENTS stereo/mono decision rule note (no code/settings/policy edits). Refreshed automatic-comparison coverage for `check_live`/`field-check` and failure-diagnosis (linked vs isolated probe, persistent ring/event-state, door-arg not destination). PASS: `make`, `make -C port contracts`, `git diff --check`. No hardware/audio regeneration.

**Prior completed:** automatic-comparison diagnosis docs (commands/reports, isolated-vs-linked, failure checklist; docs only). SuperCard HT1 physical test matrix + lamp-battle DMA wording correction (EWRAM source increments, BG2VOFS fixed; docs only). HT1 battle milestone docs reconciliation. Input/preview/build doc reconciliation (`README`, checklist, intros) including EBBR/EBGSB dequeue projection distinction and patch-check docs; PROGRESS not edited by that task.

**Still needs doing (docs):** `docs/port-inventory.md` still had stale "EBGSB cold-map only (not EBBR)" wording noted as out-of-scope in a prior iceman result; confirm current docs are fully consistent after later edits. No code/ledger/build changes.

## Archived queue — Thumb/playback QA (compact)

- **deepseek DONE:** isolated compiled-Thumb `eb_queue_take` (`$C0:75DD` M16/X16 DBR=$7E PBR=$C0) matrix in `check_reset_thumb.py` — 9 successes + 32 rejections, full 32-byte queue/canary comparisons, no SRAM writes. PASS: `make -C port reset-thumb-check menu-check`, `make`, contracts, `git diff --check`. Synthetic only.
- **flint DONE:** ROM-free playback interface tests in `tools/port/test_fidelity.py` (Playback.advance key/frame order, timeout, no-read-before-sync; synthetic Route.capture/Fidelity.replay order/ticks; wrong title capture). PASS: `python3 -m unittest -v tools.port.test_fidelity` (then 21 tests), `make`, contracts, `git diff --check`. No emulator/production/CPU-contract changes.
