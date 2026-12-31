# Routine pipeline

Verified baseline from the combined object checks: EBBR 90/998 and EBGSB 80/931, 593,843 cases. Inventory-only STATUS.md starts at zero. See docs/routine-batch.md for operations.

Top five inventory blockers by affected entries: F89A7C indexed read (86), C0841D direct page (50), C3E7F4 indexed read (40), C08EED pointer transfer (30), C086DE incomplete routine (26). Recompute after verification.

```sh
export PATH="$PWD/build/usr/bin:$PATH"
make
python3 -m unittest discover -s tools/port -t . -p 'test_*.py'
git diff --check
```

Phase 1 complete. Polish requires EB_POLISH=1. Next: balance account reservations and update caps.
Phase 2 complete. Both accounts balanced, independent caps and resets, 289 tests passed. Next: archive history.
Phase 3 complete. Archives in docs/archive. Manual handoff IDLE. Open engineering A: C01A86 bounded fill. B: C08D92 converted tiles and reachable publication. See docs/codex-blockers.md. Next: blocker cards.
Phase 4 complete. Ranked cards in build/routine-batch/task-cards.jsonl. Next: time probes and parallelize.
Phase 5 complete. 290 tests. Same 11 EBBR probes (5,061 cases, publication mocked): serial 3.245s, pool 0.952s. Next: evaluate highest viable card on both patches.
