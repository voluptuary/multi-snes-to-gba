# Automation recovery

- [x] Verify premium dispatch skips unsupported cards and preserves failure diagnostics.
  Replay added EBBR $F89A7B to the 185-pair baseline without losses. Both broken
  probes failed. The collection check and 313 tests passed.
  Preview current assignments with `python3 -m tools.port.agent_lane dry-run`.
  Use `python3 -m tools.port.agent_lane status` to inspect the dedicated checkout.
Baseline main d42bd27, no running service. SQLite snapshot build/routine-batch/automation-1798768807.sqlite.
STATUS reported 23/1929 isolated, 38 linked. Recount before accepting changes.

- [x] 1 Bound discovery and run python3 -m tools.port.routine_service --self-test
- [x] 2 Replay recipes before sweep and consume new acceptance once
- [x] 3 Recover stale manifest, integrate verified output, guard handoffs
- [x] 4 Cache probes and parallelize independent checks
- [x] 5 Read live limits with reserve and fallback
- [x] 6 Schedule isolated account lanes and simulate failures
- [x] 7 Correct input and service docs

Replay recovered 185 isolated pairs including eight current recipe IDs. Three obsolete IDs stay inert.
Resume at first unchecked item. Keep services stopped during edits. After each item run

    export PATH="$PWD/build/usr/bin:$PATH"
    make && make -C port contracts && python3 -m unittest discover -s tools/port -t . && git diff --check

Run make collection-check after 3, 4, 6 and at finish. Commit explicit source paths locally only.

## Account smoke run and restart
From the detached automation checkout inspect `python3 -m tools.port.agent_lane status`
and the two lane rows in build/routine-batch/lanes.sqlite. Run
`python3 -m tools.port.agent_lane once` only if the smoke run has not already
claimed a card on each account. Do not repeat calls to clear a failed gate.
Review `git log auto/integration` before starting continuous work with
`python3 -m tools.port.agent_lane start`. Stop with `python3 -m tools.port.agent_lane stop`.
Keep main separate. Only the user merges the local integration branch.
