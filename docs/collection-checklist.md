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
| mGBA development restart/retained-row checks | mGBA PASS | `menu-probe-check` uses synthetic SRAM and in-memory overlay; verifies expected row/copy/erase behavior and retained records across restart path (development harness). |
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
| English launcher / selectable collection flow | DEV ONLY | Development launcher/menu/title flow exists; mGBA launcher-art/menu-probe checks cover local development images. Native title screens before file selection are development-only (no title reveals, idle demos, audio, or original input timing). |
| North American cartridge artwork packaging | NOT IMPLEMENTED | Final packaging/artwork acceptance not complete; local art inputs are development-only and not committed. |
| `build/native/The EarthBound Collection - File Menu.gba` treated as development image | DEV ONLY | Local standalone development cartridge produced by `make -C port menu-cart`; used by mGBA checks. |
| `The EarthBound Collection.gba` reserved for finished port | NOT IMPLEMENTED | Reserved release name only; no finished release cartridge. |
| US EarthBound release patch requirement | DEV ONLY | Release target is one BPS against the user's clean US EarthBound SNES source (both input BPS files specify CRC32 `DC9BB451`). No release patch generated from the donor-based dev build. |
| Single `The EarthBound Collection.bps` distribution | NOT IMPLEMENTED | Source: clean unheadered North American `EarthBound (USA).sfc`, 3,145,728 bytes, CRC32 `DC9BB451`. Output: the finished `.gba`. No ROM files in the release. |
| Standalone patch content audit | NOT IMPLEMENTED | Replace the Mother 1+2-based development shell before generating a patch. Do not include the donor cartridge, unused ROM data or unrelated assets in the target or patch. |
| Clean-room patch application | NOT TESTED | With only the US source and BPS, verify source checks, apply using an independent BPS patcher, byte-compare against the final GBA build and boot both games. Reject wrong regions, headered or modified inputs. |

## GBA hardware and timing checks

| Check | Status | Evidence / note |
|---|---|---|
| Mode 4 VRAM byte-write limitation handled via EWRAM scratch | DEV ONLY | `port/gba/eb_menu_probe.c`: "Mode 4's VRAM is halfword-only. Compose byte pixels in separate EWRAM below the save scratch, DMA to the hidden page, flip during VBlank." |
| Game Pak DMA fixed-source ROM caveat handled | DEV ONLY | `port/gba/eb_intro_video.c`: "Game Pak DMA advances a ROM source even in fixed-address mode. Keep the fill word in writable stack RAM instead." (caption clear uses writable stack word). |
| SNES/GBA viewport crop documented/applied (`8,32,248,192`) | DEV ONLY | Preview code/checks use 240x160 GBA viewport centered from 256x224 SNES source crop `(8,32,248,192)`; see [docs/collection-intros.md](collection-intros.md). |
| SRAM_V113 / byte SRAM save type and access discipline | NOT TESTED | EarthBound-specific hardware save-type/header/access validation on real GBA not completed. Do not assume Mario build results apply. |
| Cartridge speed / waitstate selection | NOT TESTED | No EarthBound-specific real-hardware cart-speed validation recorded. |
| Interrupts / VBlank timing on hardware | NOT TESTED | No real-hardware IRQ/VBlank timing validation for this preview path. |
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

## Verification split (prior development evidence)

| Check | Status | Evidence / note |
|---|---|---|
| `menu-check` bedroom collision/map decisions | HOST PASS (prior) | 696 map decisions matched in the traced EBGSB bedroom collision/movement check (Astra's recorded evidence; not rerun by this doc update). |
| `menu-probe-check` bedroom/door samples | mGBA PASS (prior) | 18 scripted room + 18 walking + 8 door samples matched BGR555 references in the local mGBA probe path (Astra's recorded evidence; not rerun by this doc update). |
| `launcher-art-check` standalone upstairs smoke | mGBA PASS (prior) | Standalone button-only test (commit `efc3eb7`) matched four references (`giygas-title-0.png`, `onett-ref-3950.png`, `door-ref-300.png`, `door-ref-444.png`) and verified all 32 KiB SRAM unchanged from review through return. No overlay, injected save, hardware, or power-cycle claim. |
| Real hardware / power cycle / whole-game acceptance | NOT TESTED | No hardware, power-cycle, or whole-game acceptance implied. |

## References

- [docs/collection-intros.md](collection-intros.md) — manual smoke checklist, viewport/layout, source-to-native notes, gaps.
- [docs/port-inventory.md](port-inventory.md) — module-by-module exported functions and verified `// SRC:` ledger entries.
- [docs/gba-hardware.md](gba-hardware.md) — upstream Mario GBA hardware checklist (structural reference; results are Mario-only).
