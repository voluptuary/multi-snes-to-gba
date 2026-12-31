# Resume here

Batch stopped. The manifest was copied to build/routine-batch/pre-patch.sqlite.
Task 1 needs the missing build/scheduler-quota-fixes.patch. Keep the batch
stopped until that patch and task 4 pass. Confirm which account hosts Astra
before choosing task 6 caps. Then run task 7 against the fresh STATUS.md.

```sh
git apply --check build/scheduler-quota-fixes.patch
git apply build/scheduler-quota-fixes.patch
make
make -C port contracts
git diff --check
export PATH="$PWD/build/usr/bin:$PATH"
python3 -m unittest discover -s tools/port -t . -p 'test_*.py'
```

Manual [handoff](HANDOFF.md) is IDLE. [Engineering A and B](docs/codex-blockers.md)
remain open. A covers C01A86 and the C0841B pointer and controller paths.
B covers C08D92 sprite publication and C0B039 color math. See [pipeline
baseline](STATE.md) and [batch operations](docs/routine-batch.md).

History only: [progress](docs/history/PROGRESS.md), [combined checks](docs/history/combined.md),
[handoffs](docs/history/HANDOFF.md), [completed queue](docs/history/QUEUED.md).
