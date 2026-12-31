# Codex engineering assignments: expand native coverage

## Continuous engineering queue

`--engineering` adds two lanes for **previously rejected** entries alongside
scalar simplification. One scheduler alternates the lanes and interleaves
one engineering step with one simplification job, groups identical contracts,
and verifies each proposal on every applicable patch before publishing. The
two accounts are not two concurrent checkouts. The command-line `--preflight
--engineering` controls and the seeded priority entries are `via control`,
not model-authored results.

| Lane | Subscription routing after free workers | Admitted work |
|---|---|---|
| A: compiler | Both accounts | Bounded indexed WRAM summaries and a proven mixed-width byte fill |
| B: hardware | Both accounts | Ordered write-only effects with register, scratch and flag checks; `$C0:8D92` also feeds both linked sprite adapters |

After `make collection-check` has built both current links, use the
[routine batch operations guide](routine-batch.md). With the scheduler stopped,
`python3 -m tools.port.routine_batch --preflight --engineering` runs the
controls without any model calls. Use `--refresh` once after an incompatible
tools change, after backing up the stopped manifest. Read `STATUS.md` and
`build/routine-batch/run.log`. Stop via `tmux send-keys -t eb-routines C-c`.
Do not start a second service or quota database.

Workers receive a decoded contract, not checkout access. They return
expressions, never executable Python. The trusted compiler emits C from
an allowlist. A response is journaled as `verifying` before fresh Thumb
compilation and SNES9x comparison. Only passing C and evidence enter
`port/probes/engineering/` on the current local verification branch.
Failures supply the first diagnostic to the next attempt. Inspect the
`engineering` table in the manifest for cases, revision and evidence.

`$C0:841B` has a bounded countdown control. Entry M8/X16, D+$7B bit 14
set and D+$81 other than 1 select the early RTS. The probe rejects other
inputs with $FFFF before any writes. Controller reads, pointer advancement
and caller integration remain open.

`probe passed` is **not** a production compiler rule, hardware binding,
or cartridge coverage. Indexed summaries assume the metadata's bounded
index (`index_max` and `index_offset_max`) and pre-bound words. Hardware
effects record the bytes to deliver in order, not a simulated bus. Neither path proves that every caller
satisfies its preconditions. Source and adapter checks cannot prove pixels.
When eligible work runs out, the watcher waits for changed compiler commits
or inputs; it does not invent new verification contracts.

Use the prompts below in repository sessions for work beyond those
boundaries, including extending the trusted compiler and wiring gameplay.

## Copy one prompt into each session

**A — compiler and callers**

> Read AGENTS.md, HANDOFF.md and docs/codex-blockers.md. Continue assignment A
> on both patches at $C0:1A86, a dependency of $C0:B67F. Prove the first
> comparison separately from the back edge with a different accumulator width.
> Work on the shared compiler, not generated C. Prove the input contract,
> add positive and rejection tests, verify against each patch, then rerun
> discovery and test newly eligible callers. Continue with the next shared
> compiler blocker while the gates pass. Report measured gains and blockers.

**B — native GBA hardware and verification**

> Read AGENTS.md and docs/codex-blockers.md. Implement assignment B for both
> patches. Read docs/native-sprite-hardware.md. Trace additional callers of
> $C0:8D92 and connect the corrected size/base adapter to converted
> tiles and reachable publication. Compare the actual linked display to the
> source at named checkpoints. Continue with the next supported
> hardware family while the gates pass. Report the exact integration needed
> from A; never count a mock, empty handler or trace alone as a port.

Run sequentially if there is only one checkout. For parallel work use
separate local branches, worktrees **and independent build directories**,
each with access to the authorized local inputs and tools. Do not share
writable emulator state, generated objects or the live batch manifest.
If only one environment has the inputs, serialize the verification there.
Do not start a second scheduler. Follow the repository's stop rules and
subscription limits. No credentials, API keys, purchased credits or pushes.

## Establish the baseline

Read `README.md`, `Makefile`, `port/Makefile`, `PROGRESS.md`,
`docs/flag-ledger.tsv`, and `HANDOFF.md`. Respect existing work and the
single-writer batch manifest. Routine source changes use the manual handoff.

```sh
export PATH="$PWD/build/usr/bin:$PATH"
git status --short
git diff --stat
git diff --cached --stat
make
```

After integrating assignments A and B, isolated comparisons passed for
**170 of 1,929** discovered title-specific entries (593,843 cases).
The remaining **1,759** consisted of 1,628 untested entries and
131 possible hardware dependencies. These
counts are not a whole-game percentage. A new batch starts its own counts
from zero. Use `STATUS.md` and `build/routine-batch/routines.tsv` for its
current state, not as permanent baselines.

| Patch | Discovered | Probe verified | Untested | Possible hardware |
|---|---:|---:|---:|---:|
| EBBR | 998 | 90 | 840 | 68 |
| EBGSB | 931 | 80 | 788 | 63 |

Run this from the repository root before and after each change. It reads
the verified local images without writing the scheduler database. **Pending
means eligible, not verified.** Missing images or references block verification.

```sh
python3 - <<'PY'
from tools.port.routine_batch import analyze, discover, discover_transfers, inventory, verified_images
from collections import Counter
for game, image in verified_images():
    graph = analyze(image)
    units, summary = discover(image, graph, include_heuristic=False)
    rows = list(inventory(image, graph, units, summary, discover_transfers(image, graph)))
    print(game, len(rows), Counter(r[-2] for r in rows))
    for addr, size, parents, calls, hw, state, reason in rows:
        if addr in (0xf89a7b, 0xc3e7e3, 0xc08d92, 0xc0b039):
            print(f'{addr:06X}', state, hw, reason)
PY
```

## A — compiler and callers

Own `tools/port/native_leaf.py`, `native_calls.py`, `recompile.py`,
`snes_to_gba.py` and their focused tests, subject to existing edits.
Coordinate shared frontend or probe changes before editing them.

The EBBR `$F8:9A55` and `$F8:9A60` specializations and the bounded
initialization loops through `$C0:927C` are already covered. Preserve those
tests. The indexed-read work below concerns the remaining generic paths.

1. Reproduce the unbound `LDA absx` at EBBR `$F8:9A7C`. Follow the
   `$C3:E7E3` caller in both patches: EBBR calls the helper at `$C3:E7F2`;
   EBGSB encounters an indexed read at `$C3:E7F4`. Do not transplant
   addresses, bounds or caller contracts between titles.
2. Prove M/X, DBR/PBR, index range, access width, aliasing and flag effects
   from code and callers. Distinguish mutable WRAM from constant ROM.
   Test boundary indices, high bytes, sign extension, wrap and invalid spans.
   Reject unproven reads, including a word straddling a proven byte window.
   If the full range cannot be proven, keep the generic path blocked and
   test a proven caller specialization separately.
3. Recompute callers after each leaf. Follow unresolved edges to the first
   actual blocker, counting distinct affected callers per title. Prioritize
   shared causes, not the number of times the same diagnostic appears.
   Next candidates: entry widths at `$C0:8756`, then branch joins and
   bounded loops. Require consistent state on every edge and termination
   evidence; never suppress a rejection to increase the count.

## B — native GBA hardware and verification

Own the relevant `port/` HAL, `port/gba/` binding and focused host/link
tests. Agree on an interface with A before changing shared compiler files.

1. Confirm the candidate byte store at `$C0:8D98` in both images. Establish
   the actual bank, value, ordering, timing and affected sprite data. A short
   address resembling a hardware register may instead be WRAM. Record the
   original trace and entry contract before designing an adapter.
2. Map the observed effect to native sprite tile selection, size and OAM
   updates. Test with non-default inputs and guard unrelated objects.
   Compare the linked GBA output to the patched SNES reference at named
   display checkpoints. Deliberately break the mapping in a test fixture
   and show that the check catches it. If an effect cannot be represented,
   document the constraint and keep it blocked.
3. Next investigate `$C0:B039` (possible `$2130/$2131` color math), then
   prioritize DMA and VBlank dependencies by reachable callers. Provide A
   with the typed binding, effect order, supported inputs, unsupported
   cases and regression command. No runtime SNES register simulation.

## Verification and handback

In an isolated build environment, run focused tests first, then:

```sh
make
make -C port contracts
python3 -m unittest discover -s tools/port -t . -p 'test_*.py'
make collection-recompile
make collection-check
git diff --check
```

For each newly supported compiler entry, use the matching patch and
`--require` as described in [the compiler guide](native-compiler.md).
For example, once the EBBR helper is supported:

```sh
python3 -m tools.port.snes_to_gba --rom "build/01 EBBR.sfc" --require F89A7B
```

Require actual nonzero comparisons for each new entry. Compare the old and
new verified **address sets**, not only totals. Separate eligibility, isolated
Thumb probes, live source calls and linked cartridge checks. Do not weaken
existing negative controls, shift frames or use GBA output as the reference.
Keep unsupported hardware outside scalar probes until its own check passes.

After green gates, make scoped local commits. Return the commit, title,
source addresses and contracts, input/output hashes, exact commands, case
counts, newly verified and lost entries, and next blocker. On failure include
the first divergent input, expected and actual result. Coordinate a single
integration pass for `PROGRESS.md` and `docs/flag-ledger.tsv`; record only
verified evidence. Rerun both titles on the combined code. The operator can
then use [the batch instructions](routine-batch.md) to reverify current output.
Follow the [repository backup policy](../AGENTS.md#commits-backups-and-pushes).
Engineering assignments commit only their scoped work locally.
