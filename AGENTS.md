# Repository goal and native port policy

Decompile the patched SNES games and compile the recovered game logic into native ARM7TDMI ARM or Thumb code for the Game Boy Advance. Apply this policy to all new SNES-to-GBA ports and their release builds.

## Port fidelity

The end goal of every SNES decompilation → GBA recompilation is a one-to-one rebuild of the original game. Make changes only where necessary to accommodate GBA hardware, screen dimensions, or input methods. Do not reinvent menu systems, redesign gameplay elements, or rework character progression. Preserve the source game's artwork, layout, behavior, rules, timing, and feel. For patched games, the verified patch is the original for this comparison.

Target gameplay performance comparable to an officially released GBA game. Verify frame pacing and input responsiveness alongside source fidelity. Document each necessary adaptation, the hardware constraint that requires it, and how it was tested. Development placeholders are not acceptable substitutes for original features in a release.

## Source of truth

- For The EarthBound Collection, use the two verified SNES patches, EarthBound Beginnings and EarthBound: Giygas Strikes Back. Preserve each hack's maps, scripts, rules, text, graphics, sound and other changes.
- Follow the Mario All-Stars workflow: identify code and data, document entry points and widths, verify byte-exact SNES rebuilds, then recover routines and compile them for ARM7TDMI. Record source addresses and test behavior. Byte-exact assembly alone does not establish a working native port.
- Use the supplied Mother 1+2 launcher and study its native GBA implementation for guidance. Neither stock Japanese game may stand in for a patched game.
- Keep ROMs, extracted content and generated cartridges out of version control.

## Runtime boundary

- Compile game logic ahead of time. Use GBA graphics, DMA, timers, interrupts, input, audio and cartridge saves. Convert assets and tables at build time where practical. Game-specific event scripts may retain their own format.
- Do not ship a 65816 or SPC700 instruction interpreter, simulated SNES hardware, an SNES ROM execution loop, or a fallback to any of these. Compiling an emulator to ARM does not satisfy this policy.
- Emulators may run on the development host for tracing, comparison and testing. Keep legacy experiments separate from native build targets. Missing routines must be explicit blockers or clearly labeled development milestones.

## Acceptance

Each EarthBound title must expose three independent player save slots. Keep both physical records of each slot together. Saving, copying or erasing one slot must leave the other two slots and the other title untouched. Verify all six slots after power cycles.

Build one selectable cartridge with an English launcher and North American cartridge artwork. Verify both choices, gameplay, input, graphics, audio, timing, and separate saves across power cycles. Check the linked code and dependencies for the runtime boundary above. Report actual test coverage and remaining gaps. Reserve `The EarthBound Collection.gba` for the finished port.

---

## Workspace & implementation standards

- **Environment & verification gate:** Workspace runs on WSL2 (`Ubuntu-24.04`). Always read `README.md`, `Makefile`, and `PROGRESS.md` before modifying build targets or directory structure. Every code change MUST compile cleanly via `make` before finishing a turn—never leave broken builds in the working tree.
- **Types & endianness:** Both 65816 and ARM7TDMI are little-endian. Use fixed-width `<stdint.h>` types (`uint8_t`, `uint16_t`, `uint32_t`, `int16_t`) rather than platform-dependent `int` widths.
- **65816 register & flag fidelity:** Explicitly document and preserve 8-bit vs. 16-bit Accumulator (`M` flag) and Index (`X` flag) widths, data/program bank registers (`DBR`/`PBR`), and carry/zero/negative/overflow semantics when lifting assembly routines into native C/ARM/Thumb.
- **Hardware abstraction:** Never hardcode raw SNES `$7E`/`$7F` WRAM or PPU (`$2100–$213F`) addresses inside recovered game logic. Route VRAM, OAM, palette, DMA, BG scroll, input, and audio through the project's native GBA port/HAL layer in `port/` or `src/`.
- **Viewport & timing:** Account for SNES (`256x224`) vs. GBA (`240x160`) viewport offsets and VBlank timing so frame pacing remains deterministic.
- **Progress tracking:** Record verified source addresses, recovered routines, and test coverage in `PROGRESS.md` (or `progress/`) only after compilation and verification pass.

## OpenCode model role assignments

Follow the role matching your active agent/model identity (or `[ROLE: ...]` prompt tag) to optimize token and rate-limit usage:

### 1. `gpt-6.3-astra` (Architect & Surgical Debugger)
- **Scope:** Native GBA `port/` HAL architecture, memory/register mapping, build/linker scripts, launcher integration, and stubborn multi-file or hardware-timing bugs where lower tiers stalled twice.
- **Behavior:** Be concise and surgical. Establish clean C interfaces, documented M/X width contracts, and build-time asset pipelines so lower-tier models can lift routines mechanically without guessing.

### 2. `DeepSeek V4.1 Flash 1214` (Primary Routine Lifter)
- **Scope:** Lifting 1–3 annotated 65816 subroutines per session into warning-free, ahead-of-time compiled C targeting ARM7TDMI, implementing state machines, and wiring existing GBA HAL calls.
- **Behavior:** Cross-check every 65816 instruction's `M`/`X` width and bank semantics against C types, preserve source addresses in comments, and run `make` before concluding.

### 3. `Flint 1.1` (Scoped Porting & Build-Time Data Worker)
- **Scope:** Single-file C routine ports with clear specs, build-time asset/palette/tile conversion scripts or lookup tables, and compiler warning cleanup.
- **Behavior:** Keep diffs strictly scoped to the requested file/function. Do NOT refactor shared headers or `Makefile` rules. If a bug spans more than 2 files or fails twice, stop and emit the handoff block below.

### 4. `Iceman` (Documentation, Disassembly Annotation & Micro-Edits)
- **Scope:** Annotating disassembled `.asm` entry points and register widths, updating `PROGRESS.md` coverage/gaps, renaming verified symbols, and formatting.
- **Behavior:** Make minimal, conservative edits. Do NOT alter control flow, pointer arithmetic, or hardware registers unless given exact replacement logic. Run `make` to confirm nothing broke.

## Session & escalation discipline (2-strike rule)

- In an autonomous port loop, a green commit is a checkpoint, not a stopping point. After verification, update `PROGRESS.md` and `docs/flag-ledger.tsv`, commit only your scoped changes, and immediately continue with the next eligible task in your role without waiting for another prompt. If a task is blocked, record it and take the next independent task.
- Yield when quota or context runs low, no eligible work remains, or a safety, two-strike, rate-limit or explicit user stop applies. Leave a concise resume note with the last completed item, next queued item and modified files. Never retry a rate-limit or context error.
- Keep each milestone focused on 1–3 routines or a single bug. In autonomous runs, use the recorded checkpoint rather than requiring a manual `/new` between tasks.
- In a shared checkout, record `git status --short`, `git diff --stat` and the `make` baseline before editing. Preserve inherited changes, including staged work and deleted archives.
- After two failures caused by your edit, stop and undo only your own broken hunks. Never restore a whole inherited dirty file. Record `Source address & symbol`, `Files touched`, `Exact compiler/test error` and `Suspected root cause` under `## Flag & Bank Ledger` in `PROGRESS.md`. Route cross-file or hardware blockers to Astra.
