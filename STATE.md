# Routine pipeline

Verified baseline from the combined object checks: EBBR 90/998 and EBGSB 80/931, 593,843 cases. Inventory-only STATUS.md starts at zero. See docs/routine-batch.md for operations.

Top five stopped-manifest blockers by potential impact: F89A7C (86), C0841D (50), C3E7F4 (40), C086DE (26), C0865F (25). Cards are estimates, not coverage.

```sh
export PATH="$PWD/build/usr/bin:$PATH"
make
python3 -m unittest discover -s tools/port -t . -p 'test_*.py'
python3 -m tools.port.routine_batch --preflight --engineering
git diff --check
```

Phase 1 complete. Polish requires EB_POLISH=1.
Phase 2 complete. Both accounts balanced, independent caps and resets, 289 tests passed.
Phase 3 complete. Archives in docs/archive. Manual handoff IDLE. Open engineering A: C01A86 bounded fill. B: C08D92 converted tiles and reachable publication. See docs/codex-blockers.md.
Phase 4 complete. Ranked cards in build/routine-batch/task-cards.jsonl.
Phase 5 complete. 290 tests. Same 11 EBBR probes (5,061 cases, publication mocked): serial 3.245s, pool 0.952s.

Phase 6 complete. 291 offline tests passed. Bounded engineering probes verified on both titles: C01A86, C08D92, C09C8F and now C0841B (512 new cases per title, Thumb bd175f26e7f901c19d76ebefb15ca0f611ef54df41ddd205a5c55f2f5863c31d). All broken controls rejected. No gain claimed for unrestricted or linked coverage.

Next: prove the remaining C0841B pointer and controller paths before integrating callers. Only the guarded timer path is proven. Stopped manifest needs backup and refresh for changed tools. No live requests made.
