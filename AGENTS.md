# Agent orientation and shared work rules

Purpose: orient agents to the project, document core engineering limits, and
keep shared-checkout work safe. User instructions take precedence over this
file. All roles start with AGENTS.md and [NEXT.md](NEXT.md). Open other
files only as needed. Workers read their assigned section of HANDOFF.md
or QUEUED.md and docs/flag-ledger.tsv. Never take an archived assignment.

## Port goal

Build one selectable GBA cartridge with an English launcher and North American
artwork for the verified *EarthBound Beginnings* and *EarthBound: Giygas
Strikes Back* SNES patches. Preserve each patch's maps, scripts, rules, text,
graphics, sound, and behavior. Adapt only for GBA hardware, screen dimensions,
and controls.

Compile game logic ahead of time for ARM7TDMI ARM or Thumb. Use native GBA
graphics, DMA, timers, interrupts, input, audio, and cartridge saves. Do not
ship a 65816 or SPC700 interpreter, simulated SNES hardware, an SNES execution
loop, or an emulator fallback. Emulators are allowed for host tracing and
comparison.

## Source and fidelity

- Compare each title only with its verified patched SNES image. Neither stock
  Japanese game substitutes for a patch.
- Use the supplied *Mother 1+2* GBA image only as menu and packaging reference.
  It is not a game source or comparison reference.
- Rebuild SNES inputs byte for byte before accepting recovered code.
- Compare the original and actual linked GBA output from equivalent states
  using the same logical inputs. Check state, events, graphics, audio, timing,
  input, and saves.
- Encode hardware differences as named, tested comparison rules. Document
  their exact mapping and scope. Never shift frames, widen tolerances, or use
  GBA output as the source reference to hide a mismatch.
- Fail closed on mismatches, unsupported required code, missing references,
  and missing required coverage. Separate isolated probes, live source calls,
  linked cartridge checks, and untested work.
- On failure, fix the shared compiler, converter, HAL, or comparison rule.
  Keep the case as a regression.

## Technical rules

- Use fixed-width types from `stdint.h`.
- For lifted routines, record M/X widths, DBR/PBR, and relevant flag effects.
  Keep verified entry contracts in [docs/flag-ledger.tsv](docs/flag-ledger.tsv).
- Keep raw SNES WRAM and PPU addresses out of recovered game logic. Route
  hardware effects through the native GBA HAL.
- Account for SNES 256x224 and GBA 240x160 viewports and documented VBlank
  timing.
- Preserve stereo while measured gameplay fits the GBA audio budget. If mono
  is required, update both titles' setup and existing-file settings together
  and test navigation, channel output, and frame timing.
- Each title needs three independent save slots with both physical records
  retained. Operations must not affect another slot or title. Verify all six
  slots after power cycles before claiming release acceptance.
- Development placeholders cannot stand in for release features.

## Inputs and generated files

Keep ROMs, extracted game content, generated cartridges, and local manifests
out of version control. The finished image name `The EarthBound Collection.gba`
is reserved for the completed port.

Read [README.md](README.md), [Makefile](Makefile), and
[PROGRESS.md](PROGRESS.md) before changing build targets or directory
structure. Every code change must leave `make` passing. Record progress and
ledger contracts only after the relevant compilation and verification pass.

## Shared checkout and commits

- Check `git status --short`, `git diff --stat`, staged changes, and the
  baseline before editing. Preserve changes you did not make.
- Stage explicit paths or hunks. Never use `git add -A` in this shared tree.
- Commit locally after scoped checks pass. Push is allowed, but never push
  files that are already excluded or must not be published (ROMs, patches,
  extracted assets, generated cartridges, credentials, passwords, or private
  account data).
- Inspect intended content, including archives, rather than relying on
  extensions or ignore rules. Do not publish compiled binaries, ROM images,
  credentials, or private account data.
- Do not edit routing configuration or another worker's files outside your
  assignment.

## Manual work

`HANDOFF.md` is the single manual handoff record. Leave it IDLE when no
worker task is assigned. A handoff names one target, exact files, verified
contracts, acceptance criteria, and commands. Keep completed evidence in
`PROGRESS.md`.

After writing a PENDING handoff for `deepseek`, `flint`, or `iceman`, run
`python3 -m tools.port.handoff` (once) to dispatch that worker, then review
the worker's diff yourself before accepting it. Run only one worker at a
time.

## Native-port automation

Use only `python3 -m tools.port.automation` for model-driven automation.
It owns the persistent queue, account reservations, offline compiler replay,
and verified integration. `tools/port/routine_batch.py` is its offline
discovery/probe/replay engine, not a second worker service. See
[docs/routine-batch.md](docs/routine-batch.md). Never edit live automation
SQLite state or start a second tmux runner.
