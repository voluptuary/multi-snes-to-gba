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
present. Keep it detached at the same commit as the main checkout. Keep
`auto/integration` local and not checked out. It may advance by verified
recipe commits; keep those recipe commits distinct from `main`. When tools
change, synchronize the same tooling commit onto `auto/integration` without
replacing its recipes, then synchronize the detached automation worktree.
Never reset that branch or delete queue state to clear a failure.

For a new checkout, supply the inputs and dependencies in README.md, create
`auto/integration` from the baseline if missing, and initialize the baseline
in the automation worktree **while stopped**:

```sh
export PATH="$PWD/build/usr/bin:$PATH"
export LD_LIBRARY_PATH="$PWD/build/usr/lib/$(cc -dumpmachine)${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
make collection-check
python3 -m tools.port.routine_batch --replay
```

The offline batch handles discovery, compilation, cached probes, source
comparisons and replay only. `--inventory` is discovery, not verification.
`EB_PROBE_WORKERS` controls local parallelism (1–16). Cache misses and
corrupt records require fresh comparisons; controls are independent.

Follow `STATUS.md` and `build/routine-batch/lanes.log` **in the automation
checkout**. Under `build/routine-batch/`, `lanes.sqlite` owns claims,
reservations and cooldowns. Old manifest history is imported read-only and
deduplicated. `replay.sqlite`, `routines.tsv` and `task-cards.jsonl` are
verification outputs, not additional queues. Inspect `local.log`, `free.log`,
`opencode.log` or `codex.log` on gate failure. Repair the cause before
resuming. Interrupted claims retain ownership and calls remain charged.

## Scheduling and acceptance

`audit` classifies the current cards without reserving work or spending calls.
Startup writes the ranked missing contracts to `build/routine-batch/contract-gaps.jsonl`.
Each row lists the blocker, affected inventory count (not a projected gain),
and rejected title/entry pairs with their first discovery restriction.
Restart after changing discovery; unsupported cards never go to workers.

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
taken back edges. Bounds are checked before each indexed access. Stores,
including helper updates, affect only a private frame until a successful
return. Overlapping byte and word fields share little-endian backing words.
Out-of-contract cases return $FFFF without publishing the frame.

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
This does not cover the D=0, DBR=0 hardware path in $C08756.

The number of ranked blockers can increase after verification: a new
verified callee stops hiding its unverified parents. Compare title/entry
pairs in the replay, not just the difference between two audit counts.

Local verification batches currently claimable cards, retaining distinct
per-title recipes for a shared blocker. Both candidate and merge replay
must show a new verified entry for every title of every added recipe.
After integration the scheduler rereads the cards for newly exposed work.

Composed recipes store a digest, not executable code. Replay regenerates
the caller and private helpers and compares the complete call to each
applicable source image, including a corrupted caller return control. The
ordinary dependency sweep and cartridge gates still apply. No gameplay
binding or transitive caller coverage is inferred.

Free OpenCode models rotate
by reservation count. OpenCode ChatGPT OAuth and Codex ChatGPT device login
use distinct lanes. No alternate Codex home or API keys. Unsupported cards
wait for a tested ABI. Free proposals go through the same verification as
premium proposals. Functional failures can escalate; quota waits do not
transfer ownership. Premium retries use Terra then Astra.

Per-account five-hour/weekly caps default to Luna 50/500, Terra 10/50 and
Astra 2/10. `EB_LUNA_18000` and `EB_LUNA_604800` configure OpenCode;
`EB_CODEX_LUNA_18000` and `EB_CODEX_LUNA_604800` configure Codex. Substitute
TERRA or ASTRA as needed. Zero disables a route. Codex live limits and the
15% reserve (`EB_RESERVE_PERCENT`) can delay but never raise these caps.

Workers supply bounded expressions, not executable patches or tests.
The trusted renderer and replay compare native Thumb with patched SNES
code and reject negative controls. Integration requires a strict increase
in verified title/address pairs without losses, then serialized rechecking
including `make collection-check`. Only the local integration ref advances.
Isolated routines do not establish linked gameplay or real-hardware acceptance.
