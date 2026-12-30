# EarthBound Collection GBA acceptance checklist

What must be right for *The EarthBound Collection* native GBA build to meet the repository's acceptance bar, and what has actually been verified so far.
This follows the structure of [docs/gba-hardware.md](gba-hardware.md) (upstream Mario hardware checklist) but **does not copy Mario test results as EarthBound results**.

Status values used here: `HOST PASS`, `mGBA PASS` (development evidence only), `DEV ONLY`, `NOT IMPLEMENTED`, `NOT TESTED`.
Do not read any `PASS` row as real-hardware or gameplay-complete acceptance.

## Save slots (six independent slots)

| Check | Status | Evidence / note |
|---|---|---|
| 3 EBBR + 3 EBGSB slot layout, paired primary/backup records | HOST PASS | `eb_save` host/Thumb checks exercise paired records, payload masks, repair, and slot indexing (`make`, `make -C port reset-thumb-check`). |
| Copy/erase/setup isolation (one slot/title leaves others untouched) | HOST PASS | `hal_smoke`/reset-thumb/save fixtures cover copy, erase, settings, and unrelated-partition isolation on synthetic SRAM. |
| Startup repair/blanking behavior for damaged pairs | HOST PASS | Host/Thumb startup-repair fixtures (`eb_save_startup` / `eb_slot_repair`) cover single/double payload damage cases. |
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
| US EarthBound source vs cached outputs | DEV ONLY | `tools/port/collection_source.py` expects clean unheadered `EarthBound (USA).sfc` (3,145,728 bytes, CRC32 `DC9BB451`) + `build/Patches070326.zip` (or `EARTHBOUND`/`TEBC_PATCHES`). It may reuse previously prepared checksum-verified local patched outputs when source is absent; it rebuilds/writes outputs when an explicit source is provided. |
| US EarthBound release patch requirement | DEV ONLY | Release target is one BPS against the user's clean US EarthBound source (both input BPS files specify CRC32 `DC9BB451`). No release patch generated from the donor-based dev build. |
| Single `The EarthBound Collection.bps` distribution | NOT IMPLEMENTED | Source: clean unheadered North American `EarthBound (USA).sfc`, 3,145,728 bytes, CRC32 `DC9BB451`. Output: the finished `.gba`. No ROM files in the release. |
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
| Sound / timers on hardware | NOT IMPLEMENTED | Audio/SPC path unported; no timer/sound hardware acceptance. |
| Real GBA boot/display/input | NOT TESTED | No real GBA run recorded for this collection preview. |
| Flash cartridges / emulator BIOS matrix | NOT TESTED | No EarthBound-specific flash-cart or BIOS-matrix run. |

## Gameplay / post-intro status

| Check | Status | Evidence / note |
|---|---|---|
| EBBR post-intro path | DEV ONLY | Beginnings reaches the opening roll / party preview path only; no bedroom/playable world loop. |
| EBGSB bedroom / upstairs landing (specialized) | DEV ONLY | EBGSB reaches a playable bedroom and upstairs landing: D-pad movement begins at frame 3925 in the traced path, `B` exits to preview, first upstairs exit changes landing lighting, return to the bedroom remains lit. Other exits, field commands, general world/NPC logic, gameplay saves, audio, and hardware validation remain gaps. |
| Collision / movement scope | DEV ONLY | Native EBGSB bedroom collision/accepted-movement path is specialized (loaded 64x64 collision ring, `$C2:00B9..00D8` offsets/masks, normal dry-floor path). No ladder, water, event, NPC, other walking style, or general world collision support. |
| Door/script scope | DEV ONLY | Only the traced upstairs door pair / first light change is specialized (`$CF:0615` / `$CF:04DA` queue path). Not general door/script execution. |
| Battle engine | NOT IMPLEMENTED | No battle runtime. |
| SPC700 audio/music/SFX | NOT IMPLEMENTED | No audio playback. |
| End-to-end playable EarthBound Beginnings / Giygas Strikes Back | NOT IMPLEMENTED | Development preview / room milestone only; not whole-game acceptance. |

## Per-game fidelity acceptance

The shared US input establishes patch compatibility only. For **each**
game, use its patched SNES rebuild for script decisions, frame timing,
controls, map and NPC behavior, palette and sound. Shared native code
does not imply the same expected result. Compare save effects within
the chosen game's format, then check that the other title was untouched.

| Scope | Reference | Does not establish |
|---|---|---|
| Launcher | Supplied cards and localized selector | Any in-game behavior |
| EBBR | `51BC901B`, `build/native/ebbr/` | EBGSB coverage or gameplay after the opening roll |
| EBGSB | `F096A9AD`, `build/native/ebgsb/` | EBBR coverage or world behavior outside the recovered route |

Review each title's own list of scenes in the fidelity report.
Passing all generated captures means all **registered** checkpoints ran,
not that all scenes in that game have been discovered.

## Verification split (prior development evidence)

| Check | Status | Evidence / note |
|---|---|---|
| `menu-check` bedroom collision/map decisions | HOST PASS (prior) | 696 map decisions matched in the traced EBGSB bedroom collision/movement check (Astra's recorded evidence; not rerun by this doc update). |
| `menu-probe-check` bedroom/door samples (synthetic fixture) | mGBA PASS (prior) | Test-only `menu-probe.gba` with injected in-memory SRAM/seed/growth fixtures (no `.sav`/ROM written; `--restart` carries only SRAM bus snapshot). Recorded probe milestone: 19 scripted room (`len(ROOM_SAMPLES)`) + 131 walking/return (93 west + 38 return) + 8 door samples matched BGR555 references; 221 frame comparisons covering all 218 generated PNGs plus live EBGSB name substitution; both synthetic restart checks passed. B navigation/cancellation is distinct from save-affecting copy/erase/setup confirmation (Astra's recorded evidence; not rerun by this doc update). |
| `launcher-art-check` standalone button-only (recorded milestone) | mGBA PASS (prior) | Standalone `menu-cart` cartridge (no overlay/injected save). Recorded milestone (not the earlier aborted standalone EBBR run): same boot verified EBBR six globe phases/loop, 29 roll references (835 one-step pixels), unchanged review SRAM, selector return via B-back path, original 18-frame swap, EBGSB setup without touching the EBBR partition, EBGSB title/bedroom/landing/return, and unchanged SRAM from review through return. Recorded totals: 50 standalone frame comparisons. Historical partial smoke (`efc3eb7`, four references) is not the current coverage claim. No hardware or power-cycle claim. |
| Real hardware / power cycle / whole-game acceptance | NOT TESTED | No hardware, power-cycle, or whole-game acceptance implied. |

## References

- [docs/collection-intros.md](collection-intros.md) — manual smoke checklist, viewport/layout, source-to-native notes, gaps.
- [docs/port-inventory.md](port-inventory.md) — module-by-module exported functions and verified `// SRC:` ledger entries.
- [docs/gba-hardware.md](gba-hardware.md) — upstream Mario GBA hardware checklist (structural reference; results are Mario-only).
