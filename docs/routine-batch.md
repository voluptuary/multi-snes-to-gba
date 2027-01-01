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

Local packed-byte, bounded list and byte-selector rules run before model calls.
List probes accept negative heads or one node at offset 0..31 with a negative
successor. Other shapes reject before writes. Selector probes cover all 256
low-byte values. Neither proves that gameplay callers meet the probe ABI.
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
