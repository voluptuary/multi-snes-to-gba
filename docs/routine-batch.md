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

`EB_PROBE_WORKERS` sets the process pool size (default CPU count capped at 16,
range 1–16). Successful probes are cached under `build/routine-batch/probe-cache`
by image, generated units, harness and toolchain. Corrupt entries are misses.
Preflight and engineering controls run independently of the cache.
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
Codex reads both windows with `account/rateLimits/read`. Set
`EB_RESERVE_PERCENT` to change the 15% reserve. At the reserve the lane
waits until reset. The caps apply when readings are missing or stale and
for OpenCode OAuth, which has no Codex device session. Refusals do not
consume local quota. Zero caps still disable a route.

The optional `routine_service` watches for eligible work and changed inputs.
Run one service for the shared checkout. It owns the SQLite manifest and build
outputs while active. Follow `build/routine-batch/run.log` and `STATUS.md`.
Do not reset or edit the manifest while a service is running. Stop the service
with the repository's `eb-routines` tmux session before changing its inputs.
For service flags, limits, and routing, inspect
`python3 -m tools.port.routine_service --help` and
`tools/port/routine_workers.py`. Never place credentials in this document
or a worker prompt.

On a tools-only mismatch the batch backs up SQLite to `stale-*.sqlite`
and signals the supervisor to rebuild once. Other gate errors stop it.
Export a stopped snapshot with `python3 -m tools.port.export_recipes SNAPSHOT`.
Review the JSON before updating `port/recipes.json`. Only matching contract IDs
are replayed. Each expression goes through the trusted renderer and both
positive and negative comparisons. A changed manual HANDOFF.md gets a new
claim. Repeating identical content will not dispatch again, even after a crash.

## Account lanes

From the main checkout the commands below use its registered sibling
worktree ending in `-automation` when present. Run
`python3 -m tools.port.agent_lane dry-run` to preview the highest ranked
eligible cards without model calls or new reservations. The preview uses
local cooldowns and does not query the provider. Premium lanes skip cards
without a verification contract before claiming them. Free workers may
still analyze those cards.

For continuous runs follow `build/routine-batch/lanes.log` in the automation
checkout. The old `run.log` belongs to the separate routine service.

Use a clean automation checkout with no other batch active, local inputs as
listed in README, and a local `auto/integration` branch. Keep that branch
free of checkouts so Git can advance it safely. From a detached checkout
of that revision, initialize the cartridge links and coverage once.

```sh
export PATH="$PWD/build/usr/bin:$PATH"
make collection-check
python3 -m tools.port.routine_batch --replay
python3 -m tools.port.agent_lane start
python3 -m tools.port.agent_lane status
python3 -m tools.port.agent_lane stop
```

The tmux session is `eb-lanes`. Use `once` instead of `start` for one card
per ready lane. After reboot run `start` again. Claims, reservations, delays
and parked reasons persist in `build/routine-batch/lanes.sqlite`. Interrupted
cards stay with their account. The second lane uses OpenCode OAuth unless
`~/.codex-b` exists, in which case it uses that Codex home.

Terra takes the first two attempts and Astra the third. Luna summarizes
parked failures in continuous mode. The three free models return bounded
proposals or analysis notes under `build/notes`. Only declarations for
recognized contracts can change the recipe file. Other blockers receive
analysis and require engineering work to add a safe ABI. The scheduler
accepts no worker patches, test edits or comparison changes.

Private worktrees hold the inputs. Worker CLIs receive only a restricted
proposal directory and prompt. The scheduler compares complete isolated
address sets, runs the gates again on a serialized cherry-pick with
`collection-check`, then advances only the local integration ref. Inspect
the lane logs under `build/routine-batch` and merge that ref yourself.

Isolated Thumb comparisons establish only routine-level coverage. They do not
establish linked gameplay or full-game fidelity. `make collection-check`
remains the cartridge and opening-replay gate.
