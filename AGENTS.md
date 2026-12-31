# Repository goal and native port policy

Decompile SNES *The EarthBound Collection* and compile the recovered game logic ahead of time into native ARM7TDMI ARM or Thumb code for the Game Boy Advance. Use the upstream *Super Mario All-Stars* recompilation that this repository was forked from as a roadmap and source of tools, conventions, and test harnesses. Apply this policy to all new SNES-to-GBA ports and their release builds.

## First priority for every agent — automate the port and its fidelity checks

The goal is one unattended run from verified SNES input to a tested native GBA
cartridge. **Manual intervention should be needed only when a check fails.**
Prioritize reusable translation rules, native HAL bindings and automatic test
generation over rebuilding or inspecting individual scenes by hand. This
applies to the build and test pipeline.

1. Automate code and data discovery, byte-exact SNES rebuilds, ahead-of-time
   compilation, asset conversion, linking and testing for both games. Reuse
   verified inputs and unchanged conversions. Always test the current output.
2. Use each title's verified patched SNES ROM as its own reference. Run the
   original and the actual linked GBA ROM on the host from equivalent starting
   states with the same logical actions. Generate cases from code, tables,
   scripts and reachable paths. Compare game state, events, graphics, audio,
   timing, input response and save behavior. Keep end-to-end boot and gameplay
   replays alongside routine checks.
3. Encode necessary hardware differences in named, tested comparison rules.
   Map SNES controls to GBA actions including holds and releases, project the
   256×224 source into the intended 240×160 viewport, and align observations
   to documented VBlank, display and audio timing. Record the constraint,
   exact mapping and scope of each exception. Compare everything else exactly.
   Never search nearby frames, widen tolerances or replace source references
   with GBA output to make a failure disappear.
4. Fail closed for mismatches, unsupported required code, missing references
   and missing required coverage. Report the title, input and output hashes,
   source address or checkpoint, reproducible inputs, first divergence and
   expected versus actual values. Distinguish untested work from passed checks.
   A partial development run cannot certify the full game.
5. On failure, fix the shared compiler, converter, HAL or comparison rule at
   its source. Keep the failing case as a regression and rerun automatically.
   Passing cases advance without manual review or per-scene approval.

## Port fidelity

The end goal of every SNES decompilation → GBA recompilation is a one-to-one rebuild of the original game. Make changes only where necessary to accommodate GBA hardware, screen dimensions, or input methods. Do not reinvent menu systems, redesign gameplay elements, or rework character progression. Preserve the source game's artwork, layout, behavior, rules, timing, and feel. For patched games, the verified patch is the original for this comparison.

Target gameplay performance comparable to an officially released GBA game. Verify frame pacing and input responsiveness alongside source fidelity. Document each necessary adaptation, the hardware constraint that requires it, and how it was tested. Development placeholders are not acceptable substitutes for original features in a release.

Preserve the stereo and mono choices while stereo fits the GBA budget.
If measured gameplay load shows stereo breaks frame pacing, input response
or continuous audio, use mono only for the collection. Update both games'
initial setup and existing-file settings together so players are never
offered an unavailable mode. Test forward and back navigation, existing
save compatibility, both output channels and the timing improvement.

## Source of truth

- For *The EarthBound Collection*, use the two verified SNES patches: *EarthBound Beginnings* and *EarthBound: Giygas Strikes Back*. Preserve each hack's maps, scripts, rules, text, graphics, sound, and other changes.
- Follow the upstream *Super Mario All-Stars* workflow: identify code and data, document entry points and register widths, verify byte-exact SNES rebuilds, then recover routines and compile them for ARM7TDMI. Record source addresses and test behavior. Byte-exact assembly alone does not establish a working native port.
- Use the supplied *Mother 1+2* GBA ROM as an approximation of the target startup menus, launcher flow, and packaging, and study its native GBA implementation for guidance. Neither stock Japanese game may stand in for a patched game.

## Commits, backups and pushes

- Commit locally by default. Only the main engineer may push, and only
  when the user explicitly requests a push for that operation. A backup,
  commit, sync request or prior authorization is not standing permission.
- The only project file types excluded from a requested push are **compiled
  binaries and ROM images**. This includes object files, executables,
  libraries, compiled cartridges and original, patched or rebuilt ROMs.
  Check contents, not just suffixes, including archives and outgoing history.
  If an archive cannot be inspected, stop and report it before publishing.
- Source, documentation, tests, scripts, patches, assets, generated source,
  `collection/` and archives are not excluded by name or location. Review
  the intended paths explicitly; ignore rules are not a push policy. Never
  publish credentials or private account data. If an outgoing commit contains
  excluded content, stop rather than rewriting history or force-pushing.
- Worker assignments and unattended batches are local-only. They cannot
  authorize publication or change their own file permissions.

## Runtime boundary

- Compile game logic ahead of time. Use GBA graphics, DMA, timers, interrupts, input, audio, and cartridge saves. Convert assets and tables at build time where practical. Game-specific event scripts may retain their own format.
- Do not ship a 65816 or SPC700 instruction interpreter, simulated SNES hardware, an SNES ROM execution loop, or a fallback to any of these. Compiling an emulator to ARM does not satisfy this policy.
- Emulators may run on the development host for tracing, comparison, and testing. Keep legacy experiments separate from native build targets. Missing routines must be explicit blockers or clearly labeled development milestones.

## Acceptance

Each EarthBound title must expose three independent player save slots. Keep both physical records of each slot together. Saving, copying, or erasing one slot must leave the other two slots and the other title untouched. Verify all six slots after power cycles.

Build one selectable cartridge with an English launcher and North American cartridge artwork (similar in startup menu experience and packaging to *Mother 1+2*). Verify both choices, gameplay, input, graphics, audio, timing, and separate saves across power cycles. Check the linked code and dependencies for the runtime boundary above. Report actual test coverage and remaining gaps. Reserve `The EarthBound Collection.gba` for the finished port.

---

## Workspace & implementation standards

- **Environment & verification gate:** Workspace runs on WSL2 (`Ubuntu-24.04`). Always read `README.md`, `Makefile`, and `PROGRESS.md` before modifying build targets or directory structure. Every code change MUST compile cleanly via `make` before finishing a turn—never leave broken builds in the working tree.
- **Types & endianness:** Both 65816 and ARM7TDMI are little-endian. Use fixed-width `<stdint.h>` types (`uint8_t`, `uint16_t`, `uint32_t`, `int16_t`) rather than platform-dependent `int` widths.
- **65816 register & flag fidelity:** Explicitly document and preserve 8-bit vs. 16-bit Accumulator (`M` flag) and Index (`X` flag) widths, data/program bank registers (`DBR`/`PBR`), and carry/zero/negative/overflow semantics when lifting assembly routines into native C/ARM/Thumb.
- **Hardware abstraction:** Never hardcode raw SNES `$7E`/`$7F` WRAM or PPU (`$2100–$213F`) addresses inside recovered game logic. Route VRAM, OAM, palette, DMA, BG scroll, input, and audio through the project's native GBA port/HAL layer in `port/` or `src/`.
- **Viewport & timing:** Account for SNES (`256x224`) vs. GBA (`240x160`) viewport offsets and VBlank timing so frame pacing remains deterministic.
- **Progress tracking:** Record verified source addresses, recovered routines, and test coverage in `PROGRESS.md` (and `docs/flag-ledger.tsv` for M/X/DBR/PBR entry contracts) only after compilation and verification pass.

---

## Per-agent queue — `Check QUEUED.md`

This is a separate manual trigger, not an automated dispatcher. When the
user says `Check QUEUED.md`, the selected worker (`deepseek`, `flint` or
`iceman`) must:

1. Read `AGENTS.md`, `QUEUED.md`, `PROGRESS.md`, `docs/flag-ledger.tsv` and
   `HANDOFF.md`. Use your actual agent name, not the provider/model or the
   last handoff target. Read the shared instructions and execute **only your
   named section** of `QUEUED.md`. These are explicit assignments even if
   `HANDOFF.md` is IDLE, DONE or names another agent. Leave it unchanged.
2. For PENDING work, check the baseline before edits, mark your section
   IN PROGRESS, then complete all its tasks and tests without another prompt.
   Resume your own interrupted work from its notes after checking the tree;
   never duplicate a live run. If identity is unclear, no assignment exists,
   or your section is DONE or BLOCKED, report that and stop. Astra reviews
   queue status on this trigger rather than taking a worker's tasks.
3. Respect the queue's file boundaries and shared-checkout safeguards. On
   green, record evidence in your result slot, mark only your section DONE,
   and commit only your own hunks. Queue result slots serve as worker progress
   notes; Astra consolidates them into `PROGRESS.md` on the next `Work on The
   EarthBound Collection` trigger. No ledger changes unless explicitly assigned.
   Report `Work done!`, tests, commit and limitations.
4. Apply the same two-strike and quota stops. For this trigger only, record
   blockers in your own QUEUED result slot instead of `HANDOFF.md` or
   `PROGRESS.md`, mark BLOCKED after two failures and leave other sections
   untouched. Never edit routing files, launch another agent or self-assign.

`Finish your tasks.` continues to use `HANDOFF.md` only. Astra also reads
`QUEUED.md` at the start of regular collection work to avoid collisions and
review finished or blocked assignments. Only Astra may add or reassign work.

## Unattended routine batches

When the user requests an unattended routine run, Astra may build, test,
start and resume `tools/port/routine_batch.py` in tmux. Its deterministic
SQLite scheduler may assign routine jobs via `opencode run` without manual
handoffs. This is separate from `Check QUEUED.md` and `Finish your tasks.`
Do not consume or modify those assignments, or duplicate active work.

- Use only the requested free workers (DeepSeek Flash, Flint and Iceman).
  After one retry with the diagnostic and a different free worker, allow
  only Luna low, Terra medium, then Astra medium under confirmed ChatGPT
  subscription access and configurable per-model rolling five-hour and
  weekly caps. Never use API keys, buy credits or substitute paid models.
  If access or billing is uncertain, skip that route and log why.
- For batch workers, including dispatcher preflight, a provider quota
  response is a scheduling event, not a failed attempt or session stop.
  Persist the reset time or bounded backoff, switch eligible workers and
  sleep if none are ready. Requeue timed-out jobs; skip refusals and disable
  unavailable or unauthenticated routes. Persist failures and continue with
  independent jobs after escalation is exhausted. These rules replace the
  two-strike and quota stops **only for batch job outcomes**, not errors
  in the engineer's own session or changes to the harness.
- Use a fresh isolated worktree per job. Deny tools by default. Allow only
  reads of explicitly staged routine context and edits to the one assigned
  routine file, or accept text only and have the scheduler write that file.
  Never give workers shell, Git, test, harness, config or credential access.
  Check effective permissions and reject unexpected changes. Only the
  trusted scheduler may build, compare and publish to a separate local branch.
- Require positive and deliberately broken emulator controls, limit and
  timeout tests before launch. Stop dispatch on verification infrastructure
  failure. Missing reference coverage is untested, never verified. Keep
  status and decisions current. Batch workers publish only to local branches.

## Manual Handoff Workflow

This repository can use a manual, human-driven handoff workflow centered on `astra` and `HANDOFF.md`.

### Astra (`gpt-6.3-astra`) — Main Engineer

- **Trigger prompt:** `Work on The EarthBound Collection`
- On receiving that prompt:
  1. Read `AGENTS.md`, `PROGRESS.md`, `docs/flag-ledger.tsv`, and `HANDOFF.md` (to absorb any completed worker results or blockers).
  2. Check `git status --short`, `git diff --stat`, and the current `make` baseline. Preserve inherited uncommitted changes, including deleted archives (`port/game.zip`, `port/games.zip`) and untracked `collection/`.
  3. Work directly on complex engineering that drives the project forward toward a playable native GBA multi-game ROM: HAL architecture, hardware/timing, core routine lifting, build/linker integration, launcher & cartridge wiring, and stubborn multi-file bugs. Avoid spending turns in redundant verification loops on already-working subsystems when higher-impact port milestones are ready.
  4. Update `PROGRESS.md` (and `docs/flag-ledger.tsv` where applicable) and make scoped commits after green milestones. Never `git add -A`; follow **Commits, backups and pushes** above.
- **When to delegate via `HANDOFF.md`:**
  - Only delegate self-contained, mechanical, or low-complexity work that would be a poor use of Astra's tokens for a weaker agent to handle (e.g., lifting well-annotated subroutines with verified M/X/DBR/PBR contracts, single-file C ports/lookup tables/asset scripts, disassembly comments, doc/symbol cleanup, or warning fixes).
  - When delegating:
    1. Write clear, complete, self-contained instructions in `HANDOFF.md` specifying:
       - `**Status:** PENDING`
       - `**Target Agent:** <deepseek | flint | iceman>`
       - Exact files to read/edit, verified source addresses & M/X/DBR/PBR contracts (never tell the worker to guess), exact acceptance criteria, and the exact build/test command(s) to run.
    2. **Stop immediately** and tell the user clearly which agent has tasks waiting in `HANDOFF.md` so the user can prompt that agent with `Finish your tasks.`.

### Worker Agents (`deepseek`, `flint`, `iceman`) — Delegated Tasks Only

- **Trigger prompt:** `Finish your tasks.`
- On receiving that prompt:
  1. Read `AGENTS.md`, `HANDOFF.md`, `PROGRESS.md`, and `docs/flag-ledger.tsv`.
  2. If `HANDOFF.md` has `Status: IDLE` or targets a different agent, stop immediately and tell the user.
  3. Execute **all** tasks assigned to you in `HANDOFF.md` continuously without stopping until every task is completed and verified (e.g., `make` and specified test commands pass).
  4. Record your verified progress in `PROGRESS.md` (and `docs/flag-ledger.tsv` if applicable), update `HANDOFF.md` to `**Status:** DONE` with a concise summary of what changed and what passed, and commit only your scoped files if green. Never `git add -A` or push from a worker assignment.
  5. Report **`Work done!`** to the user along with a brief summary of completed work and verification results.

---

## Model role assignments

### 1. `astra` (`gpt-6.3-astra`) — Main Engineer & Architect
- **Scope:** Complex engineering, native GBA `port/` HAL architecture, memory/register mapping, build/linker scripts, launcher and *Mother 1+2*-style menu integration, core gameplay/graphics/audio porting, and multi-file or hardware-timing debugging.
- **Behavior:** Drive the port toward a working native `The EarthBound Collection.gba`. Keep interfaces and M/X/DBR/PBR contracts explicit so weaker agents can handle delegated tasks mechanically without guessing.

### 2. `deepseek` (`DeepSeek V4.1 Flash 1214`) — Routine Lifter
- **Scope:** Lifting clearly specified, annotated 65816 subroutines assigned in `HANDOFF.md` into warning-free, ahead-of-time compiled C targeting ARM7TDMI, preserving existing GBA HAL interfaces.
- **Behavior:** Cross-check every 65816 instruction's `M`/`X` width and bank semantics against C types, preserve `// SRC:` source addresses, and run `make` plus the assigned tests before reporting `Work done!`.

### 3. `flint` (`Flint 1.1`) — Scoped Porting & Build-Time Data Worker
- **Scope:** Single-file C ports with exact specs, build-time asset/palette/tile conversion scripts or lookup tables, and compiler warning cleanup assigned in `HANDOFF.md`.
- **Behavior:** Keep diffs strictly scoped to the assigned files. Do NOT refactor shared headers or `Makefile` rules unless explicitly instructed in `HANDOFF.md`.

### 4. `iceman` (`Iceman`) — Documentation, Disassembly Annotation & Micro-Edits
- **Scope:** Annotating disassembled `.asm` entry points and register widths, updating `PROGRESS.md` coverage/gaps, renaming verified symbols, and formatting assigned in `HANDOFF.md`.
- **Behavior:** Make minimal, conservative edits. Do NOT alter control flow, pointer arithmetic, or hardware registers unless given exact replacement logic. Run `make` to confirm nothing broke.

---

## Safety & 2-strike escalation

- In a shared checkout, record `git status --short`, `git diff --stat`, and the `make` baseline before editing. Preserve inherited changes, including staged work, deleted archives, and untracked `collection/`.
- Never modify agent routing/config files (`AGENTS.md`, `.opencode/agents/*`) if you are a worker agent; note any scope issue in `HANDOFF.md` for `astra`.
- After two failed attempts caused by your own edit, stop and revert **only your own broken hunks** (never restore a whole inherited dirty file). Record `Source address & symbol`, `Files touched`, `Exact compiler/test error`, and `Suspected root cause` in `PROGRESS.md` and mark `HANDOFF.md` as `**Status:** BLOCKED` for `astra`, then stop and report the blocker clearly.
- On any quota, rate-limit, or context error, stop immediately without retrying, leave the tree compiling if possible, and output a short resume note (last completed item, remaining tasks, modified files).
