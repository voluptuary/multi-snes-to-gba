# Automation recovery
Baseline main d42bd27, no running service. SQLite snapshot build/routine-batch/automation-1798768807.sqlite.
STATUS reported 23/1929 isolated, 38 linked. Recount before accepting changes.

- [x] 1 Bound discovery and run python3 -m tools.port.routine_service --self-test
- [x] 2 Replay recipes before sweep and consume new acceptance once
- [x] 3 Recover stale manifest, integrate verified output, guard handoffs
- [x] 4 Cache probes and parallelize independent checks
- [x] 5 Read live limits with reserve and fallback
- [x] 6 Schedule isolated account lanes and simulate failures
- [ ] Finish with python3 -m tools.port.agent_lane once in a detached checkout
- [ ] 7 Correct input and service docs

Replay recovered 185 isolated pairs including eight current recipe IDs. Three obsolete IDs stay inert.
Resume at first unchecked item. Keep services stopped during edits. After each item run

    export PATH="$PWD/build/usr/bin:$PATH"
    make && make -C port contracts && python3 -m unittest discover -s tools/port -t . && git diff --check

Run make collection-check after 3, 4, 6 and at finish. Commit explicit source paths locally only.
