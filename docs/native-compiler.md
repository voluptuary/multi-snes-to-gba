# Native compiler operator guide (`snes_to_gba`)

This guide covers the shared `tools.port.snes_to_gba` frontend. It compiles a
supported US EarthBound-engine HiROM input into native ARM7TDMI Thumb objects
and a JSON report. It is **not** a whole-game build, a cartridge, or proof of
gameplay/reset/interrupt/indirect-call/hardware-effect correctness.

## Inputs

- **Raw patched image (`--rom`)**: an unheadered FastROM HiROM `.sfc`, 3 or 4
  MiB, with the expected `earthbound-us-dc9bb451` reset/layout signature
  (`tools/disasm/hirom.py` trace roots come from vectors/action-table entries;
  `tools/port/earthbound_profile.py` checks size, map mode, reset vector,
  reset shim bytes, and init-byte SHA-256). The reset/layout check is an engine
  compatibility check, not BPS/patch provenance.
- **Asar source (`--asm`)**: a trusted local Asar entry file. Use only assembly
  you trust; Asar runs locally and can include local files. `--asm` requires
  either `--rom` (byte-for-byte comparison against the reference image) or
  `--sha256` (expected SHA-256 of the assembled image).
- **`--sha256`**: exact assembled-image SHA-256. When `--asm` is used with
  `--rom`, the assembled bytes must also match the reference image exactly; the
  frontend still records/checks the selected revision digest. When no `--rom`
  is supplied, `--sha256` is the required expected output digest.
- **`--require HEX`** (repeatable): require a translated hex SNES address (for
  example `--require C45F7B`). The run fails if that address is missing from the
  native routine set or is blocked.

Do not pass a headered ROM. Do not treat a compatible engine layout as evidence
that an unrelated hack is a supported EarthBound Collection title.

## How assembly is resolved

- Raw-image mode (`--rom` without `--asm`): reads the image bytes directly.
- Assembly mode: Asar is invoked as `tools/bin/asar --no-title-check
  --fix-checksum=off <entry.asm> <temp-output>` with the working directory set
  to the entry file's directory (`assembly.parent`). Relative `incbin`/include
  paths therefore resolve from the entry ASM directory, the same way Asar
  normally resolves them.
- The assembler output starts as an empty file, never a copy of the reference
  ROM. Missing code/data in a decompilation must fail instead of inheriting
  original bytes.
- On an assembly/reference mismatch, the frontend reports the first differing
  offset as `$C00000+offset`, expected/got 4-byte windows, and both SHA-256s.
- The frontend also emits a fresh byte-exact Asar reconstruction (`source.asm`
  + `data.bin`) from the traced HiROM graph and reassembles it; a rebuild
  mismatch is a hard failure.

## Commands (verified forms)

```sh
# Raw patched image -> native objects/report
python3 -m tools.port.snes_to_gba --rom "path/to/patched.sfc"

# Trusted Asar source + reference image (byte comparison) + required addresses
python3 -m tools.port.snes_to_gba --asm "path/to/main.asm" --rom "path/to/patched.sfc" --require C45F7B --require C0915B

# Trusted Asar source + expected digest (no reference image bytes supplied)
python3 -m tools.port.snes_to_gba --asm "path/to/main.asm" --sha256 <expected-sha256>

# Make wrapper (forwards ROM/ASM/SHA256/REQUIRE)
make -n snes-native ROM=demo.sfc
```

`make -n snes-native ROM=demo.sfc` expands to:

```sh
python3 -m tools.port.snes_to_gba --rom "demo.sfc"
```

The same frontend is used by `snes-to-gba`; that target adds
`--collection-dev` and requires the existing verified two-game development HAL /
launcher prerequisites. It is not a generic cartridge backend for arbitrary
patches.

## Outputs

Default object output (non-collection):

```text
build/ports/earthbound-us-dc9bb451/<input-sha256>/objects/
  source.asm        emitted Asar reconstruction
  data.bin          raw byte chunks referenced by source.asm
  rebuilt.sfc       Asar rebuild of source.asm/data.bin (must equal input)
  native.h          generated C prototypes
  native.c          generated C routine bodies
  native.o          ARM7TDMI Thumb object
  native.elf        host-callable test ELF (not padded/cartridge)
  native.bin        raw ELF binary
  report.json       machine-readable run report
```

Collection development output (`--collection-dev`, only for an exact verified
collection rebuild selected by `reset_contracts.verified_images()`):

```text
build/ports/earthbound-us-dc9bb451/<input-sha256>/collection-dev/
  ...object files above...
  collection-dev.gba
  collection-dev.fidelity.json
```

`collection-dev` uses a disposable save directory during replay checks and
publishes only the checked image. It is still a development cartridge path, not
whole-game compilation and not a new-hack HAL.

## Report fields (decision table)

| Field | Meaning | How to use it |
|---|---|---|
| `status` / `error` | Final run state (`running` during work, then `passed` or `failed`) and failure message. | Start here. A failed run leaves `report.json` with the error; object/dev image publication is guarded by the build flow. |
| `input_sha256` / `input_bytes` / `input_crc32` | Exact input identity. | Confirm you compiled the intended image/revision. |
| `assembly` / `target` | Source mode (`null` for raw image) and output lane (`objects` or `collection-dev`). | Distinguish source-vs-image runs and object-vs-dev-cartridge output. |
| `rebuild_sha256` | SHA-256 of the emitted/reassembled HiROM image. | Must match the input image for a trustworthy object build; mismatch is reported as a rebuild failure. |
| `routines` | Lowered routine table keyed by generated name. Each row includes entry/end/exits, widths/banks, DP frame bytes, scalar word slots/views, callees, `source_sha256`, `unit_sha256`, and `sites`. | Use for routine-level provenance. `source_sha256` covers the routine's original bytes; `unit_sha256` covers emitted code plus transitive callee unit hashes (a callee/table change invalidates callers). |
| `direct_targets` / `compiled_bytes` / `compiled_callers` / `excluded` | Direct-target inventory and lowering coverage. `excluded` maps target to first lowering/block reason. | Coverage is bounded to discovered direct targets. A non-empty `excluded` is expected; it means "not lowered", not "safe to ignore". |
| `direct_sites` / `sites_with_native_target` | Static decoded call-site counts over the traced graph. | These are static counts, not measured gameplay frequencies and not live-execution counts. |
| `blocked_calls` | Per blocked target: static site count, caller contracts seen (`JSR`/`JSL` + M/X), and reason. | Prioritize blockers. Contract mixes or non-16-bit caller contracts explain many graph failures; counts are static call sites. |
| `missing_required` | Required `--require` addresses that were not lowered/discovered, with reason. | Any entry here fails the run. Add/inspect the named address before trusting the output. |
| `uncompiled_vectors` | Reset/NMI/IRQ vectors that are not inside compiled routine coverage. | Expected for this frontend. Presence does not mean reset/interrupt handling is natively implemented. |
| `differential_cases` | Per-routine SNES-vs-Thumb comparison case counts. | Confirms differential probes ran for lowered routines. It is not whole-program or hardware validation. |
| `thumb_sha256` / `object_sha256` | Linked Thumb ELF digest and object-file digest. | Use to identify the compiled object artifact. |
| `output_sha256` / `party_sha256` / `linked_party_cases` / `linked_frame_comparisons` | Collection-dev-only link/replay evidence. | Present only for `--collection-dev`. They describe that specific development link/replay, not generic patch support. |
| `release_verified` | Release claim flag (set false by this build flow). | Must not be treated as a finished-cart or release-quality claim. |

## Diagnosing failures

### Assembly byte divergence

Symptoms: `assemble()` / Asar mismatch with `$C00000+offset`, expected/got bytes,
and SHA-256s.

Checks:
- Confirm `--asm` points at the intended entry file and `--rom`/`--sha256`
  identifies the intended revision.
- Remember Asar runs in the entry ASM directory; fix missing/wrong relative
  includes or `incbin` paths there.
- If using `--rom`, make sure the ASM actually assembles to that exact image.
- If using only `--sha256`, make sure the digest is for the assembled image.

### Missing roots / graph issues

Symptoms: HiROM trace/value errors such as incompatible reset layout, invalid
action target, indirect jump/call, ambiguous immediate width, overlapping
instructions, unknown restored flags, or outside-cartridge target.

Checks:
- Verify the input is an unheadered 3/4 MiB FastROM HiROM with the expected
  EarthBound US engine reset layout.
- Inspect the reported PC/address in the disassembly/front-end context; these
  are trace-ownership/width problems, not linker problems.
- Do not bypass by guessing widths or adding speculative data scans.

### Width/return conflicts

Symptoms: unsupported-leaf/block reasons such as ambiguous or non-16-bit caller,
different return ABI, inconsistent decode, or return-width inference conflicts.

Checks:
- Look at `blocked_calls[].contracts` and the routine's blocked reason.
- Confirm the candidate really has one M16/X16 direct-call contract and a
  consistent return kind.
- Treat mixed M/X or ambiguous return-width evidence as a blocker; do not force
  a guessed ledger entry.

### Dependency blockers

Symptoms: `blocked_calls` entries with unresolved callee/recursive-call/direct
call issues, or `missing_required` entries.

Checks:
- Start with `missing_required` (hard failure when requested).
- For blocked callees, inspect the named callee target and its reason first; a
  caller cannot be emitted before its dependencies are resolved.
- Use `routines[*].callees` / `unit_sha256` to understand transitive impact.

### Failed comparisons

Symptoms: differential probe mismatch from `recompile.compare` / SNES-vs-Thumb
checks, or collection replay failure.

Checks:
- Reproduce with the same input SHA-256 and inspect the named routine/case.
- Treat the first mismatch as authoritative; do not widen tolerances or search
  nearby frames.
- For collection-dev replay failures, confirm the selected image is one of the
  exact verified collection rebuilds and inspect `collection-dev.fidelity.json`
  alongside `report.json`.

## Packed DP frames and caller arguments

The compiler's private-frame model separates absolute scalar slots from
caller-DP arguments:

- **`words` / scalar slots**: absolute `$7E` scalar words selected by the probe
  layout (reported as `words` in `report.json` and `scalar_words` in
  `recompile.py` summaries, in address order). These are the routine's explicit
  scalar read/write slots.
- **`caller_words` / DP args**: read-only word reads relative to **incoming D**
  (reported as `caller_words` as `D+$..` offsets, in incoming-D offset order).
  They are passed after scalar slots, not aliased to the caller's private frame.
- **Incoming vs adjusted D**: incoming D is the caller's direct-page base at
  entry. A private-frame routine adjusts D with `TDC; ADC #-size; TCD`, so
  adjusted D = incoming D - `frame_bytes` for that frame. Local DP words/bytes
  live inside the allocated private frame; caller-word reads use the incoming-D
  offset (`dp_args`) while the routine executes at adjusted D.
- **Byte packing**: only exact same-span DP reuse is valid. Packed private
  frames may place a word at an odd offset after a single byte. A word read of a
  byte local is accepted only when the immediately following `AND #$00FF`
  discards the other byte and provisional N/Z. An odd unaligned word view is
  allowed only over two explicit adjacent aligned scalar words (little-endian
  view); it is not a third independent input.
- **Maximum nested depth**: `max_dp_bytes` is the routine's maximum simultaneous
  private-DP allocation, including nested callees. Depths above `$100` are
  rejected (`excessive DP depth`).
- **Partial initialization blocks lowering**: a read of an unbound local/value
  is rejected, and control-flow joins keep only facts initialized on all
  incoming edges. Nested calls also require initialized caller argument storage;
  missing initialization is reported as an unsupported/block reason rather than
  being guessed.

## Stat-growth specialization (`$C1:D08B`, verified milestone)

`$C1:D08B` (`eb_stat_growth`) is a lifted M16/X16, DBR=$7E, PBR=$C1 JSR routine
(see `docs/flag-ledger.tsv`). The source contract used by the native binding is:
level in A, with rate/current packed at incoming D+`$0E`/`$0F` (low/high bytes).
The generated routine has a private DP frame and nested direct calls; the report
records its `caller_words`, `max_dp_bytes`, `words`, callees, and hashes.

The collection-dev party specialization is narrow and checked:

- It binds the `$C3:F2B1` weight table as a checked four-byte window
  (`weights`, length 4) and keeps the source index calculation; changed/missing
  binding fails closed.
- The native party wrapper accepts levels `1..26` only; invalid levels return
  `UINT16_MAX` before calling the generated routine. (Source-side early
  vitality/IQ bypass is a separate reported behavior; do not treat this wrapper
  check as a full level-up model.)
- Only A (result) and the two RNG words (`random`/`auxiliary`) escape the native
  specialization. Caller D, arithmetic flags, and scratch locals are not part of
  that gameplay ABI.

Tested outputs (as reported by the existing checks):

- **Each linked cartridge** (`menu-cart` and `menu-probe` links in
  `tools/port/check_field.py`): specialized `eb_stat_growth` return A and the
  two persisted RNG words are compared against SNES9x for valid level/rate/
  current cases; invalid levels must return `UINT16_MAX` without changing the
  guarded state (weights/RNG/guards unchanged).
- **Isolated Thumb party probe** (`tools/port/routine_probe.py` / field party
  probe path): stateful growth comparisons plus random-draw/bounded-roll
  comparisons over the routine-level native link. This is probe/link evidence,
  not reset/interrupt/audio/save/hardware or whole-game certification.

For a raw-image object build that requires this routine and its known call
dependencies, the command shape is:

```sh
python3 -m tools.port.snes_to_gba --rom "path/to/patched.sfc" --require C08FF7 --require C09032 --require C1D08B --require C45F7B
```

`--collection-dev` remains limited to the exact verified collection rebuilds and
the existing native HAL/launcher prerequisites.

## Safety notes

- The object ELF/bin is host-callable test output, not a padded GBA ROM.
- `--collection-dev` refuses non-verified collection revisions (`no collection
  HAL for this revision; native objects only`).
- No report field here certifies full-game translation, reset/interrupt
  behavior, audio, saves, hardware timing, or physical-cart compatibility.
