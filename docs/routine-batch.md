# Native port automation

Use one scheduler. From the main checkout:

```sh
python3 -m tools.port.automation doctor
python3 -m tools.port.automation audit
python3 -m tools.port.automation dry-run
python3 -m tools.port.automation start
python3 -m tools.port.automation status
python3 -m tools.port.automation stop
python3 -m tools.port.automation resume
```

`doctor` builds and loads the mGBA harness in a private worktree and
previews ranked contracts. Neither diagnostic spends calls. `start` and
`resume` launch the same durable queue under tmux `eb-lanes`. `once` runs
local candidates then at most one job per ready model lane in the foreground.
Wait for the session to exit after `stop` before changing code or inputs.
This is the only worker scheduler. Manual HANDOFF.md assignments remain
separate.

## Workspace and recovery

Commands use the registered sibling worktree ending in `-automation` when
present. A fresh fork needs only one checkout. If using a sibling, keep
it detached at the same commit as the main checkout. Keep
`auto/integration` local and not checked out. It may advance by verified
recipe commits; publish verified recipe data to `main`, never push the
integration or probe branches. When tools
change, synchronize the same tooling commit onto `auto/integration` without
replacing its recipes, then synchronize the detached automation worktree.
Never reset that branch or delete queue state to clear a failure.

Private card and worker checkouts share a Git administration directory.
Both paths hold `eb-worktrees.lock` in that directory only during
`git worktree add` and `remove`. Model calls, compilation, and source
comparisons stay outside the lock. Do not prune worktrees during a run.

The scheduler resolves branch tips at runtime. Prior revision IDs in logs
and evidence are historical, not queue keys. After a history rewrite, keep
the recipe tree and queue intact, synchronize the detached checkout, then
run `doctor` before `resume`. Do not rewrite SQLite rows.

Recipe and probe commits use the workspace Git identity. If `commit.gpgSign`
is enabled, the configured Git signer must work unattended in the scheduler's
environment. Signing failure stops publication; no unsigned retry is made.
Git signatures are independent of source comparisons and account login.

### Optional publication on each verified merge

Disabled by default. For a maintainer checkout authorized to publish to
`origin/main`, set `git config --local earthbound.publishRecipes true`.
The scheduler checks for unpublished recipes at startup and after each
successful integration. It accepts only additions to canonical
`port/recipes.json` that match the replay database, title gains and
negative controls. The new commit has the last `origin/main` as its sole
parent. It does not push private integration history, worker branches,
tags, the working tree or local state. No force push or unsigned fallback.

A failed push leaves accepted work local. If origins diverge, stop, fetch,
review and reconcile the checkouts before `resume`. Automatic publication
never moves a checked-out `main`; fast-forward that branch while stopped
(`git merge --ff-only origin/main`) before starting new engineering work,
then synchronize the detached sibling. Review, test, commit and push
engineering changes separately at each milestone. Disable automatic pushes
with `git config --local earthbound.publishRecipes false`.

For a fresh Git clone, supply the five local inputs and dependencies in
[README.md](../README.md). While stopped, in the checkout containing the inputs:

```sh
python3 -m tools.port.automation setup
python3 -m tools.port.automation audit
```

Setup runs `make collection-check` and `routine_batch --replay`, verifies the
active recipes including their corrupted-output controls and checks each
title/address in `port/coverage-floor.txt` in its original scope. This file
lists regression requirements, not results. The initial 202 recipes include
three historical keys not used by the current compiler. Only the other 199
count toward active recipe replay. Setup also runs the private harness check,
regenerates the ranked gaps, and previews eligible work without model calls.
After setup, use `doctor`, not `setup`, to check an existing deployment.

The offline batch handles discovery, compilation, cached probes, source
comparisons and replay only. `--inventory` is discovery, not verification.
`EB_PROBE_WORKERS` controls local parallelism (1–16). Cache misses and
corrupt records require fresh comparisons; controls are independent.

Follow `STATUS.md` and `build/routine-batch/lanes.log` **in the automation
checkout**. Under `build/routine-batch/`, `lanes.sqlite` owns claims,
reservations and cooldowns. Old manifest history is imported read-only and
deduplicated. `replay.sqlite`, `routines.tsv` and `task-cards.jsonl` are
verification outputs, not additional queues. Inspect `local.log`, `free-*.log`,
`opencode.log` or `codex.log` on gate failure. Repair the cause before
resuming. Interrupted claims retain ownership and calls remain charged.

## Scheduling and acceptance

`audit` classifies the current cards without reserving work or spending calls.
Startup writes the ranked missing contracts to `build/routine-batch/contract-gaps.jsonl`.
Each row lists the blocker, affected inventory count (not a projected gain),
and rejected title/entry pairs with their first discovery restriction.
Restart after changing discovery; unsupported cards never go to workers.
The scheduler refreshes this report again after the local integration pass.
The fixed regression set in `port/nested-calls.txt` lists one card per
line with all its original title/address pairs. Existing deployments with
`build/routine-batch/nested-cohort.jsonl` keep their original local baseline.
The scheduler never overwrites that file. `audit`
counts a nested-call card only when **all** its original title/address
pairs are verified in the current replay. Discovery and rank changes do
not count. A new deterministic contract can reclaim an inactive model
card without removing call history, account holds or failure counts.

The nested-call target requires all 235 fixed cards and zero dynamic
gaps containing a nested call. A mixed card counts once. A supported
sibling sharing a blocker key does not remove a rejected entry from
the gap report. Discovery alone cannot establish a success verdict.

`EB_PROBE_WORKERS` also limits concurrent engineering comparisons.
Each title runs in a private directory with its own source and control
builds. The parent publishes in recipe order after all titles for that
recipe pass. Use one worker to run comparisons serially.

Local packed-byte, bounded list, byte-selector and composed caller rules run
before model calls.
List probes accept negative heads or one node at offset 0..31 with a negative
successor. Other shapes reject before writes. Selector probes cover all 256
low-byte values. Neither proves that gameplay callers meet the probe ABI.

For a straight-line, frameless M16/X16 caller up to 64 bytes, discovery
checks direct JSR/JSL targets and return widths against the decoded call
graph. It reuses scalar lowering bottom up, including the exact constant
signed-byte helper specialization. The isolated ABI fixes D=$1D00, DBR=$7E
and uses one shared layout for up to 32 disjoint words. A helper's updates
are visible to the next call. Recursive, unresolved, externally DP-dependent
or incompatible children are not admitted. A short accumulator return is
probe-only and cannot silently become an M16 callee.

Record callers have a separate bounded path. The recognizer checks the
branch displacements, selector helper or inline word lookup, low-byte
multiply path and complete field or chain operation. EBBR uses packed
bytes and EBGSB uses words. The probe crosses selectors and mapped records
0..7 with all 16 NVZC inputs. The chain case also checks the private
D-2 word, empty lists, paths up to eight nodes and the $FFFF bypass.
The load-and-forward wrapper must resolve to the same checked framed
operation. Cycles and invalid active indices reject before any output
write; this guard is a probe constraint, not a gameplay behavior.

Stride probes derive the stride, branch paths, bound and word slots from
decoded callers and require the checked low-byte product helper. Searches
bind the full table and exercise every first match and exhaustion. Pointer
fills bind every destination. Both include the final private counter.
Chain counts cover the $FFFF input and each start and length in an
eight-node arena, rejecting cycles and invalid links before writes. Byte
addition covers six rows and retains the hidden accumulator byte and
the destination's adjacent byte. Packed lookup covers six rows by fourteen
columns. The latter two bounds are isolated ABI restrictions, not inferred
gameplay limits. Every case family crosses all 16 entry NVZC combinations;
the control flips returned carry without modifying invalid-input guards.

The window compiler handles longer bounded callers (up to 448 bytes and
256 decoded operations) after the simpler recognizers decline. It checks
operand widths and stack contents at joins, including back edges, and
lowers branches directly to native C control flow. It allows at most 128
taken back edges except for the 224-word palette clear and bounded save
loops (1,328 bytes or 664 words). Bounds are checked before indexed access. Stores,
including helper updates, affect only a private frame until a successful
return. Overlapping byte and word fields share little-endian backing words.
Out-of-contract cases return $FFFF without publishing the frame.

For shared tails and early returns the inventory size counts **owned
bytes**, not the distance from entry to the last instruction. The trace
and independent width-aware decode must agree on those bytes, boundaries,
direct call sites and return ABI. Skipped instructions are not compiled.
The window control corrupts every successful caller exit, not the final
textual return or any private helper. The indirect action root uses the
M16/X16 indexed JSR at $C0952B and membership in its word table. It is
tested with even D+$88 offsets 0..58, not a live dispatch trace.

Nested window helpers rebase private DP below the caller, gather compact
field runs, check failure separately from a legitimate $FFFF return and
scatter only on success. A ROM-reading helper must agree with the caller's
column geometry. M8 helper returns require normalization before the next
accumulator operation. Both M8 and M16 inputs are compared for mixed entry
contracts. A CPX/BCC join can ignore incoming M only when both successors
set it immediately. PHB can feed an eight-bit PLA, not a word pull.

The word-transfer probes cover both alignments and counts 0..65, including
the discarded odd byte. Long copies validate both complete pointer spans,
then copy last byte first. Palette probes include $7F WRAM. The private
comparison watchdog includes marshalling and bounded loops, not game
timing. It allows 32,000 Thumb instructions for large palette operations,
100,000 for large nested field frames and 400,000 for full save operations.
The 96-color gradient and blend probes allow 800,000 instructions and
16 source frames to reach the return breakpoint. Sprite construction
allows 40,000 instructions. Stream expansion allows 160,000 instructions
and eight source frames. These are isolated completion watchdogs only,
not changes to cartridge timing checks or frame comparisons.

The stream probe uses synthetic command sequences, not extracted assets.
It covers short and extended lengths, literal, repeating, incrementing,
overlapping, bit-reversed and backward copies. Its 1,280-byte input and
2,048-byte output must fit entirely; references must start inside the
already produced prefix. Unreadable streams and output overruns reject
without publishing scratch or destination bytes.

String length tests all 256 possible first terminators before X8 wraps.
Append tests both lengths 0..15. Measurement binds four font pointers
and their width windows from each verified image. Tile release binds the
classification and mask columns for 1,024 indices. No ROM data is stored
in recipes. The byte-index shift probes pass Y in bits 0..7 and the entry
M8 tag in bit 8 of the host's third argument. Each actual DEY breakpoint
must match the expected countdown; both widths preserve X8 on return.

Isolated save comparisons reset all 8 KiB of private SNES SRAM per case
and check every byte, including unused space. EBBR records are $550 bytes,
EBGSB records $500. Probe all 36 source/destination pairs including aliases;
the sole writing transfer must be terminal, with both spans checked before
writing. Sum and XOR checks cover the payload after the $20-byte header.
Load probes use the first record of each pair and validate three WRAM
payload spans. Initialization tests all six physical records per title.
Its clear and header copy commit together only after checking the target
stride, source header pointer and bounded terminator. None of this
establishes linked or power-cycle persistence.

These are fixed D=$1D00, DBR=$7E **isolated** comparisons. Test families
include four active records with eight selectors, six party rows with
fourteen inventory positions, and six combatant rows. Equipment tests bind
only selected columns of the first 64 rows from the applicable rebuilt
image as extra read-only inputs. Threshold probes require A in {1,2,4},
and permission and threshold probes require X < 64. Every extra input
is checked unchanged. Neither recipe nor generated C embeds table bytes.

The $C08496 contract requires $7E:4212 bit 0 clear and the existing
$C0841B countdown contract. $C08456 writes only within a six-byte window
at $7E:3000 or $7E:7FFE. Cases cover held/changed buttons, both repeat
channels, merging, recording and pointer advancement across $8000.
For $C08756 and $C0878B the source instead executes the actual waits,
and a breakpoint checks D=0, DBR=0, M8/X16 at each $C08496 entry.
The native probe compares the completed operation: latch already pending
or a completed VBlank edge, auto-read ready, countdown active. Delay
accepts one or two ticks; a second tick requires edge waits and recording
disabled. These are not GBA interrupt or scheduling tests.
The seven-word row clear checks the same child entry and requires zero
visits for its $FFFF bypass. $C086DE covers immediate space only; waiting
for an allocator page change is not part of that contract.

For $C08726 and $C08744 the host reset shim moves to $00:8000 so the
original NMI vector and $00:8147 trampoline remain intact. The source
enables NMI and runs the actual interrupt, stopping before the latch
increment at $C0818E to check D=DBR=0, M8/X16 and a cleared latch. Check
the resulting WRAM, registers and ordered PPU/HDMA writes. Require empty
queues, no pending DMA or fade, and the callback already inhibited. The
native probe returns the completed transition, not GBA interrupt timing.

Sprite probes cover both buffers, up to one descriptor per priority,
eight list steps, clipping, redirected lists, and the final packed byte
at capacity. $C08B26 is tested from X8 and X16; REP normalizes the
indices but cannot recover discarded high bytes. The two buffers and
their neighbors are compared even on a no-op. This is **not** linked
sprite publication, OAM DMA, or pixel coverage.

Record open ($C104EE) and clear ($C10F40) compare selectors 0..10,
eight records, acyclic chains of up to eight nodes, and at most 504
tiles per record. Open checks allocation, exhaustion, and reuse; clear
also checks the $FFFF bypass. The renderer requires a matching digest
over the caller and its private callees, binds the box and tile columns
from the applicable patch, and rejects a busy row queue before mutation.
The isolated watchdogs are 60,000 Thumb instructions and 12 SNES frames.
No live UI, timing or linked coverage is implied.

Row erase ($C43739) and scroll ($C437B8) use eight selectors and four
records. Width is 1..8, height is 2, 4 or 6, and the 96-byte tile window
starts at $3000. The mask helper receives only the patch's classification
and bit-mask columns. The erase helper receives no ROM columns. Both
helpers update the caller's private copy before it commits the result.

The $C2F0D1 probe accepts lists of zero through eight indices in 1..32.
It reads the word at offset 28 of each 94-byte row, then calls $C2EFFD
with a mapped index in 1..32. The helper uses the patch-specific
five-byte table. The comparison includes the first truncation above 32.

The command ring ($C0ABE0) tests all command bytes and eight cursors.
Only command zero writes $2143. Other commands update the ring and
toggle byte. The $C0AC01 and $C0AC0C probes check the single port
writes directly. For $C0AFCD, indices 0..9 select four byte columns.
Compare the adjacent WRAM bytes and both ordered writes to $2130 and
$2131. These are source register events, not sound or display output.

For $C097DC and $C099DD the action table must contain the entry and
the indexed JSR at $C0952B must use M16/X16. The host binds a 16-byte
script window at $7E:3000 and Y in 0..12. $C09D03 pops an even byte
offset from 0..138 or reports a negative free head. $C099DD inserts
the node after a distinct active offset and consumes two script bytes
even on failure. EBBR $C097DC consumes one more byte on either path.
EBGSB $C097DC instead updates a word and clears a companion field
for selectors 0..7. Compare the whole bound arrays, including unselected
nodes, on both paths. $C10C72 forwards to the checked position caller
only after both REP instructions and the return ABI are established.

The descriptor probes compare the queue path only. At $C0865F inside
the wrappers, check D=0, DBR=0 and M16/X16. Relocate the shim arguments
to $1B00 to leave the bank-zero queue cursors intact. Check all 32 slots,
wrap, the load threshold and overlapping descriptor fields. Reject immediate
DMA, a full queue, misaligned write cursors and interrupt-dependent waits.
The standalone writer still uses the ordinary D=$1D00, DBR=$7E contract.

The terrain probes compile the movement and footprint trees into direct
Thumb calls. Each child uses the same staged words as its parent, with
direct-page offsets specialized to the full call depth (82 bytes at most).
The 64×64 byte map, its trailing word-read guard, actor shape indices and
patch-specific columns are read-only. Check shape indices 0..16, actors
0..22, all eight directions, and all 64 sample masks. A late rejection
must not publish even an earlier successful child's writes.

The four action-return probes verify the action table and only the
fragments reached from each entry. $C09A0E branches into $C099C3 after
the current-action load: recycle the successor, not the current action.
The stack probes bind $7E:3000, allow 2- or 3-byte pops up to top 16,
and check the extra byte read by the full-width bank load. Empty stacks
take the recycle path. Include stop/unlink failure after recycling in
the unchanged-frame checks.

The color tick window checks four groups of 15 colors, with 45 live
channel words per 48-word stride. The divisor in the unused tail is
1..32767. Both the residual and increment are strictly below it, so
each active channel needs at most one subtraction. The 244 back edges
cover 4 group entries, 60 color entries and 180 subtractions. These
are isolated state comparisons, not palette publication or timing tests.

The number of ranked blockers can increase after verification: a new
verified callee stops hiding its unverified parents. Compare title/entry
pairs in the replay, not just the difference between two audit counts.

Local verification plans each title's dependency edges before claiming a
caller, retaining distinct recipes for a shared blocker. Include hidden
deterministic prerequisites even when only the parent is ranked. A
missing, cyclic or unclaimable prerequisite cannot count as planned;
a planned recipe is not a verified gain. Both candidate and merge replay
must show a new verified entry for every title of every added recipe.
After integration the scheduler rereads the cards for newly exposed work.

Composed recipes store a digest, not executable code. Replay regenerates
the caller and private helpers and compares the complete call to each
applicable source image, including a corrupted caller return control. The
ordinary dependency sweep and cartridge gates still apply. No gameplay
binding or transitive caller coverage is inferred.

The service can dispatch DeepSeek, Flint and Iceman concurrently. Each
free model handles one request at a time. A validated answer releases
the model for another request while the original card stays claimed
through verification. Separate logs include the model and recipe ID
prefix. A timeout or transport failure installs the model cooldown before
the reservation is released. Check `status` for the current verification
log and `lanes.log` for the outcome. The two subscription
lanes still run one job each. Model work can start during local replay.
At most two private replays run at once, and integration remains serialized.
The foreground `once` command keeps
its single job per lane. Prefer DeepSeek for
at least 20 instructions or 10 outputs, Flint for at least 13 instructions
or 8 outputs below that tier, and weight routine work 4:1:1 in favor of
Iceman (`EB_ICEMAN_WEIGHT`, reservations in the last five hours). These
are scheduling preferences, not estimates of provider quotas. Cooldowns
exclude the affected free model before selection.
The lane log reports elapsed time and a sanitized category, never raw CLI
output. `timeout` means the 150-second worker deadline; `empty` means no
usable answer. `transport` covers CLI/discovery errors (see the category
and exit code). All keep the reservation but do not count as a functional
failure. A free model's transport error does not suspend the other two.

OpenCode ChatGPT OAuth and Codex ChatGPT device login use distinct lanes.
No alternate Codex home or API keys. Unsupported cards
wait for a tested ABI. Free proposals go through the same verification as
premium proposals. Functional failures can escalate; quota waits do not
transfer ownership. Premium proposals start with Luna and escalate to
Terra then Astra on functional failures, not on quota errors.

All OpenCode ChatGPT models draw on **one** five-hour/weekly reservation
pool (`EB_OPENCODE_18000`, `EB_OPENCODE_604800`, default 50/500).
Any older explicit `EB_LUNA_*`, `EB_TERRA_*` or `EB_ASTRA_*` caps can
only tighten the shared limits. These are scheduler call counts, not
live account utilization; interactive usage is not measured. A provider
limit pauses the entire ChatGPT lane. If interactive ChatGPT works after
an early reset but a **prior cooldown** from an old manifest is still
active, stop the scheduler, run `python3 -m tools.port.automation
confirm-opencode-reset` and resume. This acknowledges only that imported
deadline, not live throttles, manual holds, reservations or future resets.

Codex fallback caps default to Luna 50/500, Terra 10/50 and Astra 2/10
(`EB_CODEX_LUNA_18000`, `EB_CODEX_LUNA_604800`; substitute TERRA or
ASTRA as needed). Zero disables a route. Live Codex limits and the
15% reserve (`EB_RESERVE_PERCENT`) can delay but never raise these caps.
The scheduler rechecks a low live balance after five minutes, without
shortening explicit provider retry delays.

Workers supply bounded expressions, not executable patches or tests.
The private replay checks a model's new recipe first. Only a source
mismatch attributed to that specific new key is returned for correction.
Failures in accepted recipes, controls, builds or merge replay still stop
the run. A passing candidate still needs the entire replay and merge gates.
The trusted renderer and replay compare native Thumb with patched SNES
code and reject negative controls. Integration requires a strict increase
in verified title/address pairs without losses, then serialized rechecking
including `make collection-check`. The local integration ref advances first.
Isolated routines do not establish linked gameplay or real-hardware acceptance.
