# EarthBound Collection GBA acceptance checklist

What must be right for *The EarthBound Collection* native GBA build to meet the repository's acceptance bar, and what has actually been verified so far.
This follows the structure of [docs/gba-hardware.md](gba-hardware.md) (upstream Mario hardware checklist) but **does not copy Mario test results as EarthBound results**.

Status values used here: `HOST PASS`, `mGBA PASS` (development evidence only), `DEV ONLY`, `NOT IMPLEMENTED`, `NOT TESTED`.
Do not read any `PASS` row as real-hardware or gameplay-complete acceptance.

## Save slots (six independent slots)

Scope (development save checks only): two 8 KiB SRAM partitions (one per title; 16 KiB total) plus selector preference bytes outside both partitions. The original `$C0:A11C` mirrored writes to `$30:7FF0` and `$31:7FF0` map to the same byte at offset `+$1FF0` within the selected 8 KiB partition on the GBA flat SRAM bus (distinct from the two 16-byte selector preference records at SRAM `0x7F00`/`0x0E007F00`). No actual cartridge power-cycle retention, gameplay progress saves, battery health, or full-game equivalence is established.

| Check | Status | Evidence / note |
|---|---|---|
| 3 EBBR + 3 EBGSB slot layout, paired primary/backup records | HOST PASS | `eb_save` host/Thumb checks exercise paired records, payload masks, repair, and slot indexing (`make`, `make -C port reset-thumb-check`). |
| Copy/erase/setup isolation (one slot/title leaves others untouched) | HOST PASS | `hal_smoke`/reset-thumb/save fixtures cover copy, erase, settings, and unrelated-partition isolation on synthetic SRAM. |
| Startup repair/blanking behavior for damaged pairs | HOST PASS | Host/Thumb startup-repair fixtures (`eb_save_startup` / `eb_slot_repair`) cover single/double payload damage cases. |
| Cold SRAM startup replay (`$EF:0B9E` through `$EF:0BF9`) | HOST PASS (prior) | `tools/port/check_save_boot.py` (via `check_save_replay`): for each title, 129 fresh SNES boots (both blank fills + every combination of bad headers/payloads across the 6 physical records) compared against both linked `eb_save_startup` functions; checks loss mask and every byte of the two 8 KiB partitions and surrounding SRAM. Passing local report `build/native/save-check.json` (not committed) / PROGRESS records 129 cases per title per link, 492 source copies and 398 fills observed, expected lost-slot masks `0..7 -> 92/9/9/3/9/3/3/1`. |
| Synthetic linked transfer checks (descending copy/fill) | HOST PASS (prior) | `tools/port/check_transfers.py` / `collection_report.py`: synthetic linked transfer evidence for `$C08EED` copy (64 cases) and `$C08F15` fill (68 cases) per title checks registers, guarded memory, overlapping buffers, and descending byte-store order in isolated and linked code (PROGRESS / passing local save-check+collection report context; not gameplay saving). |
| Two-process standalone menu erase/copy replay (synthetic) | mGBA PASS (prior) | `tools/port/check_save_replay.py`: standalone mGBA replay starts with six occupied synthetic slots; erases/copies each slot using the same logical menu actions as the source (3 held frames + 57 released frames per key), compares all 32 KiB after every operation including the two selector preference records outside both 8 KiB game partitions. A fresh process repeats the sequence using only retained SRAM bytes. Passing local report `build/native/save-check.json` (not committed) / PROGRESS records 24 operations across two processes; retained SRAM carried over only. Synthetic occupied-file coverage, not gameplay saving. |
| mGBA development restart/retained-row checks | mGBA PASS | `menu-probe-check` used the test-only `menu-probe.gba` fixture with synthetic in-memory SRAM/seed injection. Both titles retained all three expected rows across a fresh process after the standalone rebase. |
| Real power-cycle persistence on hardware | NOT TESTED | No real GBA power-cycle test. mGBA/host evidence is not hardware save acceptance. |
| Flash-cart / real SRAM persistence across cartridges | NOT TESTED | No flash-cart matrix run. |

## Runtime boundary

| Check | Status | Evidence / note |
|---|---|---|
| Native ARM/Thumb ahead-of-time game logic (`port/eb_*.c`, `port/gba/eb_*.c`) | DEV ONLY | Native C modules exist for reset/save/file-menu/party/intro state and GBA display/harness code; see [docs/port-inventory.md](port-inventory.md). |
| No 65816 CPU interpreter / ROM execution loop in native build | DEV ONLY | Native modules are C/ARM code; no 65816 interpreter is part of `port/eb_*.c` or `port/gba/eb_*.c`. Full cartridge/runtime acceptance still incomplete. |
| No SPC700 runtime emulation in native build | DEV ONLY | No SPC700 playback path is implemented in the native EarthBound preview modules; audio is unported. |
| Preview specializations distinguished from lifted SNES logic | DEV ONLY | `eb_intro_video` is a native GBA Mode 0/Mode 4 display specialization; `eb_menu_probe` is a native harness; `eb_menu_keys` and `eb_intro_set_flag` bounds guard are native adapters/guards. Lifted/verified SRC contracts are listed in [docs/port-inventory.md](port-inventory.md). |

## Shared compiler (development evidence only)

| Check | Status | Evidence / note |
|---|---|---|
| Single-image object build (`snes_to_gba.py`) | DEV ONLY | `python3 -m tools.port.snes_to_gba --rom <patched.sfc>` (or `--asm` with `--rom`/`--sha256`; repeatable `--require <hex>`) builds one unheadered US EarthBound FastROM HiROM at a time into `build/ports/earthbound-us-dc9bb451/<input-sha256>/objects/` (`source.asm`, `data.bin`, `rebuilt.sfc`, `native.c/.h/.o/.elf/.bin`, `report.json`). The object is host-callable test/build output, **not a cartridge**. |
| Paired development link (`--collection-dev`) | DEV ONLY | Only for an exact verified EBBR or EBGSB rebuild; otherwise fails closed (`no collection HAL for this revision; native objects only`). Links the existing two-game development HAL as `collection-dev/collection-dev.gba`, requires/checks generated `eb_random_draw`/`eb_bounded_roll` on the actual link, then runs shorter launcher/opening mGBA replay in a disposable save dir. Does **not** make a new hack a game cartridge and does **not** handle reset/interrupts/indirect calls/hardware effects. |
| Transitive unit hash / party binding | DEV ONLY | `plan()` records `source_sha256` and `unit_sha256` (emitted code + transitive callee unit hashes), so callee/table changes invalidate callers. `compile_field.party_header()` binds generated `$C0:8E9A/$C0:915B/$C0:9231/$C4:5F7B` to native party RNG/roll; both verified revisions must agree. Bounded check only. |
| Shared-return watch groups | DEV ONLY | `check_live.watch_batches()` reserves anchor + linked entry/return pairs under SNES `MAXWATCH` and batches automatic probes by common epilogue (`end`) because shared-return fallthrough does not push a new return address. Linked routines take precedence over isolated probes at the same address. |
| Automatic probes vs linked state checks vs end-to-end playback | DEV ONLY | Automatic probes = isolated Thumb leaves vs SNES9x (test-only). Linked state checks = actual linked cartridge path (`field-check` synthetic/generated inputs; `check_live` direct live JSR/JSL + persistent ring/event-state). End-to-end playback = mGBA exact frame/tick replay (`menu-probe-check`/`launcher-art-check`/`collection-check`). No class implies whole-game acceptance. |

## Launcher and packaging

| Check | Status | Evidence / note |
|---|---|---|
| English launcher / selectable collection flow | DEV ONLY | Standalone development launcher shows three automatic timed cards (Nintendo/credits/splash), then selector (Up/Down swap, A/Start confirm), direct title (A/Start), and file menu; B on file menu returns to selector. mGBA launcher-art/menu-probe checks cover local development images only. |
| Mother 1+2 graphics import vs ROM base | DEV ONLY | `tools/port/launcher_art.py` imports only selector graphics/logo slices from `build/inputs/Mother 1+2 (Japan).gba` (CRC32 `0x0a44569c`) once and caches verified bytes in `build/native/selector-art.bin` (CRC32 `0x80198ff0`). Neither the Japanese program/cartridge nor its ROM is the runtime base; standalone link is `port/gba/crt0.s` + `port/gba/gba.ld` + native code/resources. |
| Selector preference records | DEV ONLY | Selector stores/reads two 16-byte `MOTSEL128` records at SRAM `0x0e007f00` outside both 8 KiB game partitions; remembers last valid selection. No hardware power-cycle validation. |
| North American cartridge artwork packaging | NOT IMPLEMENTED | Final packaging/artwork acceptance not complete; local art inputs are development-only and not committed. |
| `build/native/The EarthBound Collection - File Menu.gba` treated as development image | DEV ONLY | Local standalone development cartridge produced by `make -C port menu-cart`; used by mGBA checks. |
| `build/native/menu-probe.gba` test-only fixture image | DEV ONLY | Produced by `make -C port menu-probe`; used by `menu-probe-check` with synthetic in-memory SRAM/seed fixtures. Not a manual-smoke or release cartridge. |
| `The EarthBound Collection.gba` reserved for finished port | NOT IMPLEMENTED | Reserved release name only; no finished release cartridge. |
| US EarthBound source vs cached outputs | DEV ONLY | Clean unheadered US input: `EarthBound (USA).sfc` (3,145,728 bytes, CRC32 `DC9BB451`) + two EBBR/EBGSB BPS patches from `build/Patches070326.zip` (defaults: `build/inputs/EarthBound (USA).sfc`, `build/Patches070326.zip`; overrides: `EARTHBOUND=...`, `TEBC_PATCHES=...`). `tools/port/collection_source.py` verifies/rebuilds two byte-exact Asar rebuilds (`build/01 EBBR.sfc`, CRC32 `51BC901B`; `build/02 EBGSB.sfc`, CRC32 `F096A9AD`). Without an explicit source/default file it may reuse previously prepared checksum-verified local patched outputs; with an explicit source it rebuilds/writes those outputs. |
| US EarthBound release patch requirement | DEV ONLY | Release target is one BPS against the user's clean US EarthBound source (both input BPS files specify CRC32 `DC9BB451`). No release patch generated from the donor-based dev build. |
| Single `The EarthBound Collection.bps` distribution | NOT IMPLEMENTED | Source: clean unheadered North American `EarthBound (USA).sfc`, 3,145,728 bytes, CRC32 `DC9BB451`. Output: the finished `.gba`. No ROM files in the release. The still-unreleased final single BPS is separate from local cached patch outputs. |
| Development BPS round trip | DEV ONLY | `make collection-patch-check` applies a temporary BPS with the standalone `tools/port/bps.py` reader using only the clean US image and BPS as data inputs, compares all output bytes, and replays the result in mGBA. `make collection-dev-patch` also requires the full development gate and retains `build/native/collection-dev.bps` locally on success. |
| Standalone patch content audit | NOT IMPLEMENTED | The development shell is now independently linked. Audit the eventual release patch for unused or unrelated content before distribution. |
| Clean-room patch application | NOT TESTED | With only the US source and BPS, verify source checks, apply using an independent BPS patcher, byte-compare against the final GBA build and boot both games. Reject wrong regions, headered or modified inputs. |

## GBA hardware and timing checks

| Check | Status | Evidence / note |
|---|---|---|
| Mode 4 VRAM byte-write limitation handled via EWRAM scratch | DEV ONLY | `port/gba/eb_menu_probe.c`: "Mode 4's VRAM is halfword-only. Compose byte pixels in separate EWRAM below the save scratch, DMA to the hidden page, flip during VBlank." |
| Game Pak DMA fixed-source ROM caveat handled | DEV ONLY | `port/gba/eb_intro_video.c`: "Game Pak DMA advances a ROM source even in fixed-address mode. Keep the fill word in writable stack RAM instead." (caption clear uses writable stack word). |
| SNES/GBA viewport crop documented/applied (`8,32,248,192`) | DEV ONLY | Preview code/checks use 240x160 GBA viewport centered from 256x224 SNES source crop `(8,32,248,192)`; see [docs/collection-intros.md](collection-intros.md). |
| SRAM_V113 / byte SRAM save type and access discipline | NOT TESTED | EarthBound-specific hardware save-type/header/access validation on real GBA not completed. Selector preference records and both game partitions share SRAM but are kept in separate ranges by design; no hardware save-type/power-cycle proof. |
| Cartridge speed / waitstate selection | NOT TESTED | Onett display transitions pass in mGBA at conservative CRT timing after moving caption drawing into IWRAM. No real-hardware cart-speed validation recorded. |
| Interrupts / VBlank timing on hardware | NOT TESTED | No real-hardware IRQ/VBlank timing validation for this preview path. mGBA timing evidence is development-only. |
| Sound / timers on hardware | NOT IMPLEMENTED | Audio/SPC path unported; no timer/sound hardware acceptance. The isolated synthetic PCM budget probe (`make collection-audio-check`, `build/native/audio-probe.json`) is emulator-only evidence and is not game-audio or hardware acceptance. |
| Real GBA boot/display/input | NOT TESTED | No real GBA run recorded for this collection preview. |
| Flash cartridges / emulator BIOS matrix | NOT TESTED | No EarthBound-specific flash-cart or BIOS-matrix run. |

## Isolated native audio budget probe (host-only, synthetic)

| Check | Status | Evidence / note |
|---|---|---|
| Command / report | DEV ONLY | `make collection-audio-check` builds the isolated ARM7TDMI test cartridge (`tools/port/audio_probe.c`, existing CRT/linker) and runs `python3 -m tools.port.check_audio`; JSON report: `build/native/audio-probe.json` (ROM SHA-256, per-mode frames/pairs/peak cycles/late count/channel peaks). |
| Mixer / buffer layout | DEV ONLY | `eb_pcm_mix` (`port/gba/eb_audio.c`, IWRAM ARM, noinline) mixes 8 EWRAM 16.16 PCM voices into 304-sample frames. `eb_pcm_frame_t` is 4-byte aligned with `left[304+32]`/`right[304+32]` int8 in EWRAM; static mix accumulators live in `eb_audio.c`. Mono averages gains before clipping and writes left only. |
| Clocks / DMA | DEV ONLY | Timer 0 clocks 304 samples/280,896-cycle field (`-924`, start flag). DMA1->FIFO A / DMA2->FIFO B use fixed-destination FIFO DMA (`0xb6400004`); `eb_pcm_swap` clears FIFO DMA enables before refill, `eb_pcm_start` waits for VCOUNT==175 (20 samples after VBlank) then starts Timer 0. Timer 2/3 cascade measures mix cycles in the probe. |
| Synthetic isolation / continuity | DEV ONLY | 8 deterministic LCG-noise voices only (no game ROM audio/music/SPC). Continuity checks require active mode, frame increment by 1, 548/552 pairs per frame, and 64*FRAME/512 total pairs over 64 measured frames. |
| Stereo/mono/guard/stop/deadline | DEV ONLY | Modes 1-4 (left/right/stereo/mono): silent-side isolation, stereo channel separation, mono equality/routing verified. 32 guard bytes after each 304-sample channel must remain `0x7f`; after stop DMA1/2 high bits, Timer 0 run bit, and output must be silent. `late` means mix >= 280,896 cycles (must be zero). |
| Prior measured result (emulator only) | mGBA PASS (prior) | PROGRESS recorded 64 measured fields per mode, 35,112 resampled output pairs, peak stereo 105,563 cycles (37.6%), mono 88,893 (31.6%), no missed deadlines in that isolated workload. Prior local-emulator measurement only. |
| Stereo decision rule | DEV ONLY | Preserve stereo and mono choices while stereo fits the GBA budget (AGENTS.md). If measured gameplay load shows stereo breaks frame pacing, input response, or continuous audio, use mono only for the collection and update both games' initial setup and existing-file settings together so players are never offered an unavailable mode; then test forward/back navigation, existing save compatibility, both output channels, and the timing improvement. Do not remove stereo based on this isolated test. |
| Actual game audio / combined load / hardware | NOT TESTED | No actual game music/SFX/SPC sequencing, no combined gameplay/rendering load, no input-latency-under-audio measurement, no physical GBA/cart audio output or timing. Neither title plays audio yet. |

## Gameplay / post-intro status

| Check | Status | Evidence / note |
|---|---|---|
| EBBR post-intro / room / swirl / battle command window | DEV ONLY | Beginnings reaches the opening roll, time caption, and a specialized EBBR room/field-movement preview; the verified door/lamp-approach route, Haunted Lamp swirl, and first battle command window are specialized display/event projections (recorded local mGBA/host evidence, not hardware). The command window shows the live player name and HP/PP counters, an animated wave, and six-command D-pad navigation with `B` exit to the development preview. Command execution, full fights, battle scripts/actions, audio, gameplay saves, and post-battle script execution are not implemented. No general world/NPC/script loop. |
| EBGSB bedroom / upstairs landing (specialized) | DEV ONLY | EBGSB reaches a playable bedroom and upstairs landing: D-pad movement begins at frame 3925 in the traced path, `B` exits to preview, first upstairs exit changes landing lighting, return to the bedroom remains lit. Other exits, field commands, general world/NPC logic, gameplay saves, audio, and hardware validation remain gaps. |
| Collision / movement scope | DEV ONLY | Native field movement is specialized to verified room paths (EBGSB bedroom/landing and EBBR room path use traced collision/step evidence for their own routes). Field movement is not script execution, not door/exit dispatch, and not a gameplay save. No ladder, water, event, NPC, other walking style, mirrored-room assumption, or general world collision support. |
| Door/script scope | DEV ONLY | Specialized only: EBGSB traced upstairs door pair / first light change (`$CF:0615` / `$CF:04DA` queue path) and EBBR traced first-door/lamp dispatch (`$CF:0E48` → `$F6:A880`) / swirl/battle-entry projection as verified. Not general door/script execution. |
| Battle engine | NOT IMPLEMENTED | No general battle runtime. First command window is a specialized development projection (live name/HP/PP, animated wave, six-command D-pad navigation, `B` exit). Latest verified target-window behavior (local mGBA/host only): from Bash or Check, A opens the single-enemy target window; B restores the original command and a fresh B exits. No attack resolution, Check result, command execution/actions/AI, or full fights. |
| SPC700 audio/music/SFX | NOT IMPLEMENTED | No audio playback. |
| End-to-end playable EarthBound Beginnings / Giygas Strikes Back | NOT IMPLEMENTED | Development preview / room/battle-entry milestone only; not whole-game acceptance. |

## Per-game fidelity acceptance

The shared US input establishes patch compatibility only. For **each**
game, use its patched SNES rebuild for script decisions, frame timing,
controls, map and NPC behavior, palette and sound. Shared native code
does not imply the same expected result. Compare save effects within
the chosen game's format, then check that the other title was untouched.

| Scope | Reference | Does not establish |
|---|---|---|
| Launcher | Supplied cards and localized selector | Any in-game behavior |
| EBBR | `51BC901B`, `ebbr/` manifest keys | EBGSB coverage or gameplay after the opening roll |
| EBGSB | `F096A9AD`, `ebgsb/` manifest keys | EBBR coverage or world behavior outside the recovered route |

Review each title's own list of scenes in the fidelity report.
Passing all generated captures means all **registered** checkpoints ran,
not that all scenes in that game have been discovered.

## Verification split (prior development evidence)

| Check | Status | Evidence / note |
|---|---|---|
| `menu-check` movement/map decisions | HOST PASS (prior) | Recorded traced movement checks: EBGSB 696 map decisions (280 moved, 416 blocked, 46 slides) and EBBR 768 decisions (220 moved, 548 blocked, 30 slides) across 20 candidate axes per game. Field-movement checks only; not scripts, exits, or gameplay saves (Astra's recorded evidence; not rerun by this doc update). |
| `menu-probe-check` bedroom/door/swirl/battle samples (synthetic fixture) | mGBA PASS (prior) | Test-only `menu-probe.gba` with injected in-memory SRAM/seed/growth fixtures (no `.sav`/ROM written; `--restart` carries only SRAM bus snapshot). Historical milestone: 19 scripted room (`len(ROOM_SAMPLES)`) + 131 walking/return (93 west + 38 return) + 8 door samples, 221 frame comparisons covering all 218 generated PNGs plus live EBGSB name substitution; both synthetic restart checks passed. Later recorded milestone (`collection-check`, local): 916 comparisons, all EBBR 730/730 and EBGSB 183/183 PNGs compared; both restart checks passed. HT1 recorded milestone (`make collection-hardware-test`, local mGBA/host, no physical hardware): probe 1,265 comparisons, EBBR 1,079/1,079 and EBGSB 183/183 references. B navigation/cancellation is distinct from save-affecting copy/erase/setup confirmation. |
| `launcher-art-check` / HT1 standalone (recorded milestone) | mGBA PASS (prior) | Standalone `menu-cart` cartridge (no overlay/injected save). Historical milestone: EBBR six globe phases/loop, 29 roll references (835 one-step pixels), unchanged review SRAM, selector return via B-back path, original 18-frame swap, EBGSB setup without touching the EBBR partition, EBGSB title/bedroom/landing/return, unchanged SRAM from review through return; 50 standalone frame comparisons. Later recorded milestone (`collection-check`, local): 745 standalone comparisons; 151 consecutive EBBR transition frames matched exactly on both links in the swirl milestone; EBGSB upstairs route remained verified. HT1 recorded milestone (`make collection-hardware-test`, local mGBA/host, no physical hardware): standalone and separately booted staged cartridge 1,094 comparisons each (4 launcher, 1,080 EBBR, 10 EBGSB), including 349 consecutive EBBR battle frames. No hardware or power-cycle claim. |
| Real hardware / power cycle / whole-game acceptance | NOT TESTED | No hardware, power-cycle, or whole-game acceptance implied. |

## SuperCard physical test matrix (HT1)

Development artifact only. No physical-hardware pass recorded. **Never claim padding guarantees a hardware pass.** Check the unmodified input digest before loading; after a loader changes the file (auto-patch/trim/copy), the checksum no longer identifies the tested input.

| Field | Value | Result |
|---|---|---|
| Compact image (unmodified input) | `TEBC-HT1.gba`, 524,288 bytes, SHA-256 `744506dfd3a91ce02226d4cc5cd61b6ead2935480e084b339fd1f0bf90aeab4d` | NOT TESTED as a passing boot; user-reported boot failure with SuperCard auto-patching enabled (insufficient trailing space suspected) |
| Padded image (unmodified input) | `HT1-16M.gba`, 16,777,216 bytes, SHA-256 `cf60d856b9c80501a5c6b08743c289e6f0b7258f7c4b843851a72c98b9523506` (identical through byte 524,288, `FF` padding only) | NOT TESTED |
| Auto-patch | off / on | NOT TESTED (compact + auto-patch on = reported failure; other combinations untested) |
| Trimming | off (required for padded test; do not trim) | NOT TESTED |
| Firmware version | (record SuperCard firmware version) | NOT TESTED |
| Save type | SRAM, 32 KiB (256 Kbit) if manual setting required | NOT TESTED |
| Last visible boot screen | (record: Nintendo/credits/splash/selector/title/file menu/gameplay/black/error) | NOT TESTED |
| Selector preference after power cycle | (record whether last selected game is remembered after normal save flush/power cycle) | NOT TESTED |
| Loader-modified output digest | (record if different from unmodified input) | NOT TESTED |

## Failure diagnosis (automatic comparison)

When an automatic check fails, diagnose before changing code. Never loosen tolerances, widen frame search, or use GBA output as a reference.

**Automatic test discovery / reproduction:** `make collection-recompile` auto-discovers direct-call routine candidates from the traced HiROM graph and records accepted/excluded reasons in `build/native/recompile.json` (not whole-game coverage). `python3 -m tools.port.check_live` watches fixed title routes from known anchors and includes generated movement branches (`walk_paths.paths()`: 64 direction pairs x 18 fields per game, fresh route-local SNES state) as movement-state checks; required live counts are per-route minima, not gameplay-complete coverage. `python3 -m tools.port.check_walk_video` runs the continuous launcher-art replay first, then compares temporary in-memory mGBA/SNES branches for the same generated routes as visual frames (host-only checkpoints, no new references). Use the narrowest reproducer first (`python3 -m unittest -v tools.port.test_live`, `python3 -m unittest -v tools.port.test_native_leaf`, `make collection-recompile`, `make -C port field-check`, `python3 -m tools.port.check_live`, `make -C port menu-probe-check` / `launcher-art-check`), then rerun `make collection-check` (`REFRESH=1` only when capture inputs/references intentionally changed).

1. **Hashes/title:** record the command and local report (`build/native/recompile.json`, `field-check.json`, `live-calls.json`, `menu-probe.fidelity.json`, `The EarthBound Collection - File Menu.fidelity.json`, or `patch-check.fidelity.json`). Capture cartridge/report SHA-256s, patch hashes, and manifest/thumb/probe/standalone digests as present. Keep EBBR (`51BC901B`) and EBGSB (`F096A9AD`) separate.
2. **First divergence:** routine/field checks report routine or address/symbol, game, exact input, and expected vs actual value. Frame replays report scene, first divergent tick, reference image, pixel/count bounds, and `*.fidelity.diff.png` (expected / actual / magnified delta). Do not substitute a nearby frame.
3. **Equivalent inputs:** rerun with the same rebuilt patch, same route/scene entry, same sample tick, same crop/timing rule, and same title directory. Only documented exceptions apply (256x224 -> 240x160 crop `8,32,248,192`; Beginnings roll additive 1-step channel difference; `beginnings_roll` A only on first 3 sync frames while waiting for `DISPCNT==0x700`, then source intro timing deltas). Do not extrapolate observed initial-room scroll/pose timing rules to other maps.
4. **Rerun:** reproduce with the narrow command, then rerun the full gate. Keep the failing case as a regression and fix the shared compiler/converter/HAL/comparison rule at its source.
5. **Read the report type correctly:** `field-check` failures are per-link synthetic/generated-input mismatches (or linked payload digest mismatches) on both cartridges. `live-calls.json` failures are direct live JSR/JSL caller/return comparisons from real routes: a linked-routine mismatch is in the linked cartridge path; an isolated automatic-probe mismatch is test-only (not proof that leaf runs in the GBA game). Watch batches reserve the anchor and linked entry/return pairs under SNES `MAXWATCH`; automatic probes are batched separately. Persistent-ring/event-field mismatches mean native queue/door/flag state diverged across observed contacts/fields (or an mGBA event trace was missing/truncated/repeated/skipped). Movement-state (`walk_paths`) and visual walk (`walk_video`) divergences are separate evidence classes. A door/map-object argument match certifies lookup/dispatch input only, not destination/script execution.

## References

- [docs/collection-intros.md](collection-intros.md) — manual smoke checklist, viewport/layout, source-to-native notes, gaps.
- [docs/port-inventory.md](port-inventory.md) — module-by-module exported functions and verified `// SRC:` ledger entries.
- [../hardware-test/README.md](../hardware-test/README.md) — local HT1 flashcart build/boot notes (development artifact; no physical-hardware pass recorded).
- [docs/gba-hardware.md](gba-hardware.md) — upstream Mario GBA hardware checklist (structural reference; results are Mario-only).
