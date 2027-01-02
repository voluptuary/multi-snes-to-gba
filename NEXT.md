# Resume here

## Current blocker
The zero nested-call target is open. The palette integration reached 477
entries and 94/235 fixed cards. Private field/list/math replay reached 509
entries, 98/235 fixed cards and 332 dynamic nested-call gaps. Use
`python3 -m tools.port.automation audit` for current counts. Start with the
highest-impact missing callee in the sibling checkout's
`build/routine-batch/contract-gaps.jsonl`; see [handoff](HANDOFF.md).
Routine probes are not gameplay coverage.

Exact commands (from a clean tree):
```sh
make
make -C port contracts
git diff --check
export PATH="$PWD/build/usr/bin:$PATH"
python3 -m unittest discover -s tools/port -t . -p 'test_*.py'
```

## Batch
Use `python3 -m tools.port.automation status` for live state. One scheduler
owns the queue. Stop it before changing tools, synchronize the automation
worktree, then run `doctor` and `resume`. See [operations](docs/routine-batch.md).

## Active assignments
- Manual handoff: [HANDOFF.md](HANDOFF.md) is IDLE (no worker assignment).
- Engineering A and B: [docs/codex-blockers.md](docs/codex-blockers.md).
- Flag/entry contracts: [docs/flag-ledger.tsv](docs/flag-ledger.tsv).

## Read only when needed
- [PROGRESS.md](PROGRESS.md) — verified evidence summary (generated).
- [docs/history/PROGRESS.md](docs/history/PROGRESS.md) — completed evidence history.
- [docs/history/HANDOFF.md](docs/history/HANDOFF.md) — completed handoffs.
- [docs/history/QUEUED.md](docs/history/QUEUED.md) — completed queue.
- [docs/history/combined.md](docs/history/combined.md) — combined checks.
- [docs/routine-batch.md](docs/routine-batch.md) — batch operations.

## Rule
Start from AGENTS.md and this file. Open other files only for the task at hand.
