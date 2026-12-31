# Routine batch operations

Purpose: run the local routine inventory and isolated compiler checks. The
current summary is generated in [STATUS.md](../STATUS.md). Per-entry state is
in `build/routine-batch/routines.tsv`, and the durable scheduler is
`build/routine-batch/manifest.sqlite`. Inventory-only runs use `inventory.sqlite`.
Set `EB_POLISH=1` to simplify verified leaves. Otherwise existing jobs stay
pending and engineering can still run.

## Inventory and workers

Read `build/routine-batch/task-cards.jsonl` in order. Each row groups a
first blocker and affected callers, with up to three real examples per
affected title. A singleton has one. Counts estimate potential impact.
Free workers can propose bounded expressions only. Astra handles integration
and checks the verified address sets before and after each change.

From the repository root, use the local toolchain when present.

```sh
export PATH="$PWD/build/usr/bin:$PATH"
python3 -m tools.port.routine_batch --inventory
python3 -m tools.port.routine_batch --run --agents
python3 -m tools.port.routine_batch --resume --agents
```

`--inventory` refreshes discovery and controls without model calls.
`--run` creates a fresh manifest. `--resume` validates inputs and tools
before continuing the existing manifest. Workers receive a decoded routine
contract and can return only candidate expressions. The trusted compiler
builds and compares every proposal against each applicable patched image.
Keep this process separate from manual work in `HANDOFF.md`.

## Continuous service

`EB_PROBE_WORKERS` sets the local process pool size (default 3, range 1–16).
Ready probes run in private directories. The coordinator publishes verified
results and unlocks callers. Probe reports refresh every five seconds during
active scheduling and at sweep completion. Engineering can overlap one
OpenCode and one Codex request. Optional polish runs serially between turns.

Both titles and engineering lanes use ready free workers first. Within each
subscription tier the ready route with fewer weekly reservations wins.
Per account, rolling five-hour / weekly caps are Luna low 50/500, Terra
medium 10/50 and Astra low 2/10. Override with EB_LUNA_18000 or
EB_LUNA_604800 for OpenCode and EB_CODEX_LUNA_18000 or EB_CODEX_LUNA_604800
for Codex. Substitute TERRA or ASTRA as needed. Zero disables that route.
Quota cools only the affected account. Failure or refusal consumes the tier.
STATUS.md shows local reservations and next expiry, independent of provider limits.

The optional `routine_service` watches for eligible work and changed inputs.
Run one service for the shared checkout. It owns the SQLite manifest and build
outputs while active. Follow `build/routine-batch/run.log` and `STATUS.md`.
Do not reset or edit the manifest while a service is running. Stop the service
with the repository's `eb-routines` tmux session before changing its inputs.
For service flags, limits, and routing, inspect
`python3 -m tools.port.routine_service --help` and
`tools/port/routine_workers.py`. Never place credentials in this document
or a worker prompt.

Isolated Thumb comparisons establish only routine-level coverage. They do not
establish linked gameplay or full-game fidelity. `make collection-check`
remains the cartridge and opening-replay gate.
