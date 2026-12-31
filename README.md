# The EarthBound Collection — SNES-to-GBA native port

This repository is working toward a single Game Boy Advance cartridge with an
English launcher for the two verified patched SNES games:

- **EarthBound Beginnings** (EBBR)
- **EarthBound: Giygas Strikes Back** (EBGSB)

The goal is to recover each patch's game logic and compile it ahead of time to
native ARM7TDMI code. The patches—not the stock Japanese games—are the source
of truth for maps, scripts, rules, text, graphics, sound, and behavior. Preserve
the original experience except for adaptations required by GBA hardware,
screen dimensions, or controls. The finished port must not depend on a runtime
SNES emulator, CPU interpreter, or fallback game.

## Current status

The collection is **not a playable-game release**. Local builds include the
launcher, file operations, setup and the opening of each game. Beginnings
reaches Haunted Lamp targeting (Bash and Check, B cancels); Giygas Strikes
Back reaches the upstairs landing and lit bedroom return. Combat actions,
gameplay saves and audio are not implemented. Real-hardware timing and
power-cycle persistence have not been verified. See [PROGRESS.md](PROGRESS.md) and the
[collection preview guide](docs/collection-intros.md) for evidence and gaps.

To expand the set of routines the compiler can translate, see
[Codex engineering assignments](docs/codex-blockers.md). It includes
separate prompts for compiler and GBA hardware work, a read-only inventory
check, and the tests required to count a routine as verified.

`The EarthBound Collection.gba` is reserved for the finished port. Development
images and generated game content stay under `build/`, except for the
ignored [local flashcart test](hardware-test/README.md). See the
[backup and push policy](AGENTS.md#commits-backups-and-pushes).

## Development build and checks

With no supplied source ROMs, plain `make` runs the ROM-free baseline checks.
It validates native port contracts, compiles the host HAL smoke test, checks
selected GBA-conditional sources, and compiles the generator. It does **not**
build a cartridge or verify gameplay.

The verified collection input is a clean, unheadered North American
`EarthBound (USA).sfc` (3,145,728 bytes, CRC32 `DC9BB451`) plus the two
EBBR/EBGSB BPS patches from `build/Patches070326.zip`. Local defaults are
`build/inputs/EarthBound (USA).sfc` and `build/Patches070326.zip`; override
them with `EARTHBOUND=/path/to/EarthBound (USA).sfc` and
`TEBC_PATCHES=/path/to/Patches070326.zip`. That input produces two
checksum-verified patched SNES images and two byte-exact Asar rebuilds
(`build/01 EBBR.sfc`, CRC32 `51BC901B`; `build/02 EBGSB.sfc`, CRC32
`F096A9AD`). Without an explicit source or the default file, development
builds may reuse those previously prepared local patched outputs when their
checksums match; with an explicit source they rebuild/write the patched
outputs. The planned release is a single `The EarthBound Collection.bps`
against the clean US source. Keep all SNES and GBA ROMs and their archives
out of Git. The native build uses tracked tools under `tools/` plus Asar,
Pillow, the ARM toolchain and the preview inputs described below.
Relevant checks include:

```sh
make
make -C port contracts
make -C port menu-check reset-thumb-check
make collection-patch-check   # requires actual clean US source; dev-only
```

`make collection-rom` rebuilds both SNES images and links a new GBA cartridge
from offset zero. It does not patch a Japanese cartridge. The first artwork
import reads the header logo, Nintendo card and selector graphics from
`build/inputs/Mother 1+2 (Japan).gba`; subsequent builds use the verified
local `build/native/selector-art.bin`. Supply `build/tebc-start.jpg` or
the splash archive and `TEBC_PASSWORD`. Startup advances automatically through
Nintendo, credits and the red splash. Use Up/Down to swap and A/Start to
open the selected title directly.

### Build and apply a private development patch

With the development inputs and test dependencies installed, run
`make collection-dev-patch`. This runs `collection-check`, verifies the
current reports and links, then makes a BPS from the clean US image to
the standalone development cartridge. It applies the patch in a temporary
directory, checks every byte and replays both openings in mGBA. Only a
passing run keeps `build/native/collection-dev.bps`. A new full check
clears that development patch. `make collection-patch-check` alone tests
the round trip without retaining a new patch.

Applying the resulting BPS needs only the clean North American SNES
image and the patch as data inputs. Use a BPS patcher or the included
standalone Python reader with a new output path.

```sh
python3 -I tools/port/bps.py "build/inputs/EarthBound (USA).sfc" \
  build/native/collection-dev.bps build/collection-dev.gba
```

The development patch is local, ignored by Git and limited to the
implemented gameplay described above. No release patch is available.

### Native compiler: one decompilation at a time

Use the same frontend for each compatible unheadered US EarthBound
FastROM HiROM (3 or 4 MiB). It accepts an Asar entry file with its
includes and data, or generates assembly when given just an image.

```sh
export PATH="$PWD/build/usr/bin:$PATH"
make snes-native ROM="path/to/patched.sfc"
make snes-native ASM="path/to/main.asm" ROM="path/to/patched.sfc" REQUIRE="C45F7B C0915B"
```

With `ASM=`, provide either `ROM=` for byte comparison or `SHA256=` for
the expected assembled image. Use only trusted local assembly. The compiler
assembles into an empty file, traces the resulting program from vectors and
action tables, emits a fresh byte-exact Asar reconstruction and lowers
supported call graphs to C and ARM7TDMI Thumb. `REQUIRE=` fails the run if
any named hex address is not lowered. No title selection, sibling image,
patch archive, artwork or scene playback is needed for `snes-native`.
The reset signature checks engine layout, not patch provenance.

`build/ports/earthbound-us-dc9bb451/<input-sha256>/objects/` holds
`source.asm`, `data.bin`, `rebuilt.sfc`, `native.c`, `native.h`, `native.o`,
the host-callable Thumb ELF/binary and `report.json`. The report separates
direct targets, generated callees, transitive unit hashes, unresolved code,
uncompiled vectors and SNES9x comparisons. The object is **not a cartridge**.
Do not treat a passed object build as proof of executable gameplay.
See the [operator guide](docs/native-compiler.md) for report diagnostics.
`return_width_changes` records the old and inferred M/X bits at each
corrected continuation. `sites_with_native_target` counts decoded direct
call sites whose **target** compiled, not compiled callers or live calls.

The `transfers` section lists loops with native pointer arguments.
`transfer_checks` records separate SNES comparisons for those loops.
The copy and fill routines at `C08EED` and `C08F15` can be required
like scalar routines. Their native callers supply valid spans. A compiled
transfer alone does not establish that every caller's pointers are bound.

The current **development cartridge** backend requires both verified
collection rebuilds (`make collection-source`), the existing native HAL
and the launcher/graphics prerequisites above:

```sh
make snes-to-gba ASM="build/collection/ebbr/main.asm" ROM="build/01 EBBR.sfc"
```

This writes `collection-dev/collection-dev.gba` alongside the `objects/`
directory for the selected input. The generated stat-growth call graph
includes the random draw, bounded roll, multiply, divide and remainder
operations. It is bound to native party state and checked on the actual link.
Before publishing, the compiler boots that file in mGBA and replays the
launcher and opening checks. This is shorter than `collection-check`.
The two verified revisions must agree on that binding. Other automatic
functions remain isolated until a gameplay ABI is known. A different patch
can be compiled with `snes-native` but cannot silently select either game's
HAL or graphics. This is **not** general whole-game compilation yet: reset,
interrupts, indirect calls, hardware effects and much of the program still
need translation. Run the full fidelity gate below for the collection.

### Automated rebuild and fidelity checks

With the local inputs above, the instrumented SNES9x core, mGBA development
library and Thumb test dependencies installed, run from the repository root:

```sh
export PATH="$PWD/build/usr/bin:$PATH"  # if using the local ARM toolchain
make collection-recompile     # automatic routine discovery, Thumb build and SNES comparisons
make collection-audio-check   # standalone synthetic PCM timing and routing test in mGBA
make collection-check
make collection-hardware-test  # includes collection-check; HT1-16M.gba (SuperCard) + compact TEBC-HT1.gba
```

Use `make collection-check` for an unattended development run. It includes
`collection-recompile`, rebuilds and byte-compares both SNES patches, runs the host and Thumb
checks, discovers all `tools/port/test_*.py` modules, links the standalone cartridge and test fixture, then replays both
games in mGBA. Both links use the same captures **for a given patch**. On subsequent
runs `build/native/scene-assets.json` verifies the patched images, capture
tools, core and generated files before reusing them. Editing only one
game's opening converters recaptures that game's opening from reset,
retaining the verified menu, titles and other game's scenes. Changes
to shared inputs or damaged resources force a full capture. Native code
and test results are never reused. Use `make collection-check REFRESH=1` to force
new captures. For a shorter run after a verified rebuild, use
`make -C port menu-probe-check` or `make -C port launcher-art-check`.

The shorter `collection-recompile` target works without scene capture or
launcher art. It traces direct call targets in both verified images, lowers
eligible routines and direct JSR/JSL subgraphs to C, compiles them to ARM7TDMI Thumb and
compares A/X/Y, return N/V/Z/C and bound scalar memory against SNES9x.
For private frames PLD sets N/Z from the restored direct page. Packed
frames can hold disjoint bytes and odd-offset words. Caller arguments
follow absolute scalar slots, relative to the incoming D, not the
callee's adjusted D. Unresolved or partially initialized arguments block
the caller. Frameless
REP #$31 routines clear carry and inherit N/V/Z; bare entries also inherit C.
The host varies all 16 arithmetic flag combinations across their generated inputs.
It also tests register-only candidates outside the decoded graph separately
from direct targets. Raw call patterns do not establish reachability. Those newly
discovered routines stay in isolated test binaries until their callers and
side effects are understood. See `build/native/recompile.json` for selected
addresses, comparison counts, unhandled targets and disassembly issues.

`make collection-source` and the single-image compiler use the same
HiROM trace and return-width analysis. Each generated
`build/collection/<game>/main.asm` includes one assembly file per bank.
`unclassified.bin` holds the remaining bytes and `issues.txt` lists
unresolved disassembly sites. Each rebuild starts with an empty output.

Both cartridge links use generated normal-walk direction, collision-cell,
queue reset, event enqueue, queue-head and door-interaction routines. The compiler folds the SNES six-byte
event records into native arrays and packs each sector's map objects in
source order. The full check calls the Thumb routines from each
actual cartridge and compares them with the SNES code on generated inputs.
`build/native/field-check.json` identifies the tested cartridges and patches.
`collection-check` also runs `tools.port.check_live` from fresh SNES boots.
It verifies the direct caller on the SNES stack, passes the actual inputs
to each linked field routine or isolated Thumb probe, and checks the
observed return. `build/native/live-calls.json` separates linked routines
from test-only probes and lists unobserved entries per title. Each
watch batch starts from reset and reserves one watch for the route
anchor and two per routine. Linked entries take precedence over isolated
probes at the same address. This is
routine-level evidence, not a substitute for the mGBA button replays.
The `walk_paths` section branches from each title's first free-walk
checkpoint. All 64 ordered D-pad direction pairs run for eight fields
per direction plus two released fields. Each link uses its own collision
ring and object index. Both 16.16 coordinates and the movement result
must match the original on every input field.

The full gate also runs `python3 -m tools.port.check_walk_video`. It
records two in-memory mGBA checkpoints during the standalone button
replay. Once that replay passes, it starts each SNES patch from reset,
reaches the corresponding checkpoint and compares all 18 displayed
frames on every generated branch. The crop is (8,32) through (247,191)
inclusive. No generated branch uses a color tolerance. The shorter
`launcher-art-check` exercises just the continuous replay.

Inspect `walk_video` in the standalone fidelity report for the anchor,
input segments and checked fields. `build/native/collection-check.json`
binds the development results to the current patches, cartridge links,
isolated Thumb binaries, scene manifest and separate audio probe. A
new full run clears the old summary before building. Missing coverage,
stale hashes or mismatched route sets fail the check.

`python3 -m tools.port.check_save_replay` runs the save checks after
both cartridges have been linked. Each title gets 129 fresh SNES boots
covering both blank fills and every combination of bad headers or bad
payloads across the six physical records. The checker calls the linked
Thumb startup function and compares the loss mask and every byte of
the two partitions and surrounding SRAM. The original's mirrored
`$30:7FF0` and `$31:7FF0` writes at `$C0:A11C` map to the same byte
at offset `$1FF0` in the selected 8 KiB partition. This mapping leaves
the other title untouched on the GBA's flat SRAM bus.

The standalone mGBA replay starts with six occupied synthetic slots.
It erases and copies each slot using the same logical menu actions
as the source, with three held frames and 57 released frames per key.
The comparison covers all 32 KiB after every operation, including the
selector's two preference records. A fresh process repeats the sequence
using only the retained SRAM bytes. See `build/native/save-check.json`.
Gameplay saving and physical power cycles remain unverified.

All four queue slots are exercised using each patch's own door scripts as
data. A separate test carries the same native queue through the Lamp
encounter or through the first upstairs exit, return and repeat exit.
This checks the opening events only, not every destination. Passing these
checks covers only the reported routines and routes. Full-game translation,
audio, gameplay save/resume and physical hardware validation remain open.

The mGBA button replays also compare the running cartridge's queue,
door latch and title-specific flag after each field on six opening routes.
The `event_checks` section of each fidelity report lists the checked fields
and first mismatch, separately from pixel comparisons. The SNES event
references stay in the host cache and are not linked into the cartridge.

`collection-audio-check` builds an isolated ARM7TDMI test cartridge with
eight looping synthetic PCM sources. It measures mixing time, validates
sample buffers and checks left, right, stereo, mono and stop behavior in
mGBA. See `build/native/audio-probe.json`. The measurement excludes gameplay
and sequencing. The development collection itself is still silent.

The US base ROM is not a gameplay oracle. The games have independent
references, input paths, timings and coverage gates:

| Game | Patched SNES CRC32 | Manifest namespace |
|---|---|---|
| EarthBound Beginnings | `51BC901B` | `ebbr/` |
| Giygas Strikes Back | `F096A9AD` | `ebgsb/` |

Loose PNGs exist only in temporary capture directories, removed on success
or exception. Replays read verified pixels directly from one deduplicated
`build/native/scene-frames.zip` cache. Deleting it forces a fresh capture
on the next build. For optional preview sheets run
`make collection-check FIDELITY_PREVIEWS=1`.

Capture from the matching rebuilt patch, even when both games use the same
routine address, filename or screen layout. A shared engine feature needs
separate evidence in each game that uses it. Do not require matching story
milestones, controls, maps or frame counts across games. Report a missing
route as untested rather than borrowing the other game's expected result.

Inspect `build/native/*.fidelity.json` for the cartridge and patch hashes,
per-game coverage, route inputs, frame numbers, first mismatching RGB
values and pass/fail status.
A failed pixel comparison writes
`*.fidelity.diff.png` showing the reference, GBA output and magnified color
differences side by side. The probe, standalone, hardware-test and applied
development BPS runs each require every generated reference PNG to be
checked. Exact frame numbers matter: playback never searches nearby frames
for a better match. Only the Beginnings additive roll allows a one-step
channel difference. The reports cover the implemented scenes, not either
full game. New logic still needs recovery and a verified input path.

These tests use local development inputs and synthetic save fixtures where
documented. Passing them is not a claim of complete gameplay, physical-cartridge
compatibility, or real-hardware verification.

## Native port policy

- Compile recovered game logic ahead of time for ARM7TDMI; use GBA graphics,
  DMA, timers, interrupts, input, audio, and cartridge saves.
- Keep hardware access behind the native HAL. Do not put raw SNES WRAM or PPU
  addresses into recovered game logic.
- Track 65816 accumulator/index widths and bank-register entry contracts for
  lifted routines in [`docs/flag-ledger.tsv`](docs/flag-ledger.tsv).
- Commit locally by default. Push only on explicit request. Exclude compiled
  binaries and ROMs, including copies inside archives or outgoing commits.
  Review other project files by content, not by folder or archive extension.
- Give each game three independent save slots, preserving both physical
  records per slot and isolating operations between slots and titles. Verify
  all six slots across power cycles before claiming acceptance.

See [AGENTS.md](AGENTS.md) for the full repository policy.

## Repository contents

| Path | Purpose |
|---|---|
| `collection/` | Optional local legacy prototype, outside the native build |
| `port/` | Native GBA HAL, save/menu code, development previews, and build targets |
| `tools/port/` | Port generators, contract checks, and test utilities |
| `docs/` | Port notes, verified coverage, workflow, and remaining gaps |
| `PROGRESS.md` | Detailed evidence and progress log |
| `src/`, `config/`, `tools/disasm/` | Super Mario All-Stars + Super Mario World reference disassembly and tooling from the upstream project |

The Mario disassembly and its Linux/GBA prototype are historical reference
material for the workflow and tools; they are not the current release target
and their old README claims do not describe the EarthBound Collection.

## License and game data

Tools and documentation are released under CC0 (see [LICENSE](LICENSE)).
The games and their derived data remain the property of their respective
owners. This repository does not provide game ROMs or extracted game content.
