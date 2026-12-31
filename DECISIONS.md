# Routine processing decisions

- Each preflight and batch job gets a temporary detached, no-checkout Git
  worktree with its own `opencode.json`. Deny all tools except reading
  `context/*` and `routine.c` and editing `routine.c`. Remove the worktree
  on exit. No shared or global configuration changes. Check effective
  build-agent permissions via `opencode debug agents --standalone`.
- `AGENTS.md` permits unattended batch assignments separately from the
  manual queues. The batch uses its own temporary HOME and clean environment.
  An isolated Flint CLI smoke request returned HTTP 429 (`provider.free-limit`,
  `retryAfterMs=4374000`), not a tool denial.
- Checked `opencode run --help` (`--model provider/model#variant`,
  `--format json`, `--standalone`; `--auto` is not file isolation).
  `opencode models` listed `opencode/deepseek-v4.1-flash-free`,
  `opencode/flint-v1.1-free`, `opencode/iceman-free`, `openai/gpt-6-luna`,
  `openai/gpt-6.1-terra`, `openai/gpt-6.3-astra`. Listing does not establish
  DeepSeek revision, reasoning variants, subscription billing or availability.
  The isolated profile lists all three free workers. Simulated quota and
  timeout responses switched workers and a third candidate passed the
  emulator check. Live DeepSeek passed the first job; Flint returned 429.
- The user confirmed ChatGPT Plus. The OpenCode catalog lists the exact
  Luna low, Terra medium and Astra medium variants. Following the OpenCode
  [ChatGPT provider documentation](https://opencode.ai/docs/providers/#chatgpt),
  only those requests use the CLI's normal data location with an otherwise
  empty HOME. Check `auth list --format json` for exactly one OpenAI OAuth
  connection and check model availability before dispatch. Never export
  login credentials, inherit API keys or use another provider as fallback.
  Free workers do not share this data location.
- GPT limits default to **2 calls per rolling 5 hours and 10 per rolling
  week per model**. Set `EB_LUNA_18000`, `EB_LUNA_604800` or corresponding
  `EB_TERRA_*` and `EB_ASTRA_*` variables before starting. Zero disables
  the model. Calls are reserved before launch; interrupted calls count.
  These are local batch limits, not a measure of remaining Plus allowance.
  A GPT quota response cools all three routes together. Unrelated free jobs
  can still proceed. No GPT call is needed when a free worker passes.
- Dispatcher-only upgrade: checked the previous tool hashes against the
  active manifest, confirmed only `routine_workers.py` and its offline
  test changed, rechecked both ROMs, backed up `pre-plus.sqlite` under
  `build/routine-batch/`, and recorded both metadata sets in
  `dispatcher_upgrades`. The new local branch starts at the previous
  verified tip `8567537b`. The compiler and verifier were unchanged.
- Run from the repository root with `export PATH="$PWD/build/usr/bin:$PATH"`.
  `python3 -m tools.port.routine_batch --inventory` checks both verified
  patched rebuilds, compiles three controls per title and writes STATUS.md
  and build/routine-batch/inventory.sqlite. The negative control flips
  return bit zero. A local capacity exception and a sleeping child test
  worker classification and termination, not provider behavior.
- Count static direct targets and profile roots, not speculative data or
  unknown indirect destinations. Addresses are canonical HiROM integers.
  Size is reachable bytes (NULL for incomplete walks), or the compiler's
  span for scalar routines. Hardware operands are conservative candidates
  when DBR is unknown. Indexed and indirect effects need additional analysis.
- `--run --agents` starts a fresh manifest; `--resume --agents` checks
  inputs and tools before replaying unfinished rows. The first pass uses
  the current compiler for all eligible scalar and transfer candidates.
  The second pass asks workers to simplify short straight-line leaves without embedded tables,
  then independently recompiles and compares each proposal. No raw ROM or
  test fixtures in prompts. Do not infer new coverage from simplifications.
  Scalar checks cover the observed M8/M16 entry contracts with X16,
  DBR $7E, PBR by entry, A/X/Y, NVZC, scalar and incoming-D words plus
  frame guards. Transfers use separate copy/fill checks. This cannot certify gameplay or a cartridge. No ROM tables
  in published C. The local branch is separate from the shared checkout.
- Continuous service: follow `tail -f build/routine-batch/run.log` or read
  `STATUS.md`. Stop with `tmux send-keys -t eb-routines C-c`. To start or
  resume from the repo root, including after a WSL restart:
  `tmux new-session -d -s eb-routines 'mkdir -p build/routine-batch; exec python3 -u -m tools.port.routine_service --engineering >>build/routine-batch/run.log 2>&1'`.
  This is a tmux process, not a Windows startup service. It idles after
  completion and watches for changed compiler commits and patched rebuilds.
  Cache hits still have to pass the title's current compiler and emulator.
  For a stopped batch with changed tools, back up the manifest and add
  `--refresh` to `routine_service` once. It rebuilds jobs but retains model
  reservations, cooldowns and cached proposals; crash retries use resume.
- The user's second ChatGPT device login stays in Codex. After free workers,
  EBGSB uses Codex only. EBBR prefers OpenCode at each model tier and falls
  back to the same tier on Codex if unavailable, cooling or capped. Failures
  and refusals advance the tier, not the account. Both titles share Codex
  reservations and account cooldowns. Codex checks `login status`, model/effort
  catalog and disabled features, forces ChatGPT, denies sandbox filesystem
  and network access, ignores user config and accepts only a text result.
  `EB_CODEX_LUNA_18000`, etc. override per-model caps for this account.
  `build/routine-batch/codex-not-before` is a Unix timestamp lower bound;
  the initial 40-minute hold expires 2026-12-31 06:35:32 UTC. Later
  provider cooldowns take precedence. No device tokens are copied.
- A second checkpoint preserved the 108 compiler results and nine
  simplifications when moving to the supervisor. The compiler and emulator
  comparison routines were unchanged. Previous branch tip: `0ebc1579`.
  `pre-service.sqlite` is the historical snapshot. Do not blindly restore
  it: that would roll back quota reservations. Use SQLite's durable live
  manifest and integrity checks; `checkpoint.sqlite` is for manual recovery.
- Unexpected exits get three restarts per half-hour (15/30/60 seconds).
  Verification, permission and storage errors and explicit stops are final.
  Provider failures use persisted backoff; CLI output and wall time are
  bounded. Interrupted calls count toward rolling budgets but not functional
  failures. The scheduler cannot guarantee exactly-once remote inference
  when a connection breaks after the provider accepted a request.
- Measure progress against every discovered entry; agent cleanups are
  not additional ports. The per-entry `build/routine-batch/routines.tsv`
  separates failures and unsupported contracts from tested routines.
  Rerun pointer transfers through their existing guarded ABI rather than
  treating them as scalar functions. Idle mode refreshes expired cooldowns.
- [Continuous engineering lanes](docs/codex-blockers.md) use one manifest,
  one writer and the same model reservations as simplifications. Available
  free workers take priority. When they are cooling, disabled or exhausted,
  compiler work prefers OpenCode ChatGPT with Codex fallback; hardware uses
  Codex only. Both use Luna low, Terra medium, Astra medium in order.
  Keep arbitrary repository edits, integration and new verification contracts
  in separate engineering sessions. No harness or shell access for workers.
- The queue checks the first `$C0:8D92` source stores on both images at
  preflight. `make collection-check` separately exercises the sprite adapter
  on fresh links. Neither admits this hardware routine into scalar coverage.
  For probes with at least 64 scalar slots, allow 600 seconds of host time
  for the full input sweep. This changes neither per-case execution limits
  nor comparison tolerances.
