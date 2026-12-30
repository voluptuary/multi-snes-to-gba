# Collection development intros

This guide documents the current native development previews in *The EarthBound Collection*.
It is a developer/test reference, not a statement that either game is playable.
The previews are local development artifacts; do not distribute ROMs or patched images.
For module-by-module exported functions and verified `// SRC:` ledger entries, see [docs/port-inventory.md](port-inventory.md).

## Images and inputs

- `build/native/The EarthBound Collection - File Menu.gba` is the standalone development cartridge produced by `make -C port menu-cart`.
  It links native code and converted resources from offset zero (`port/gba/crt0.s` startup + `port/gba/gba.ld` linker, no donor program/unused SNES ROM; `tools/port/menu_probe.py` erases padding and writes a standard GBA header).
  It is a development image, **not** the reserved release image.
- `build/native/menu-probe.gba` is a test-only fixture image produced by `make -C port menu-probe`.
  `tools/port/check_menu_probe.py` loads it in mGBA with synthetic in-memory SRAM/seed fixtures (and a `--restart` path that carries only the SRAM bus snapshot). It is not a manual-smoke or hardware artifact.
- `build/native/The EarthBound Collection - Opening.gba` is a local opening/development input used by the collection flow; keep it local.
- `The EarthBound Collection.gba` is reserved for the finished port and is not produced by these development targets.
- Local artwork/assets: `port/credits.png` (240x160), `build/tebc-start.jpg` or local `port/tebc.zip`/`build/tebc.zip` with `TEBC_PASSWORD` as documented in `README.md`, plus local preview inputs referenced by existing scripts (`build/cart-ref.png`, `build/reference.webp`).
  Keep ROMs, extracted content, generated cartridges, captures and zips out of version control.

## Standalone startup and source inputs

- **CRT/linker/startup:** `port/gba/crt0.s` provides the standalone GBA entry (`_start`), clears registers/memory/VRAM/OAM, copies initialized data, and calls `main`. `port/gba/gba.ld` places code in ROM at `0x08000000` with IWRAM/EWRAM sections; `port/gba/eb_launcher.c` owns the standalone startup flow.
- **Startup cards:** `eb_launcher.c` shows three timed cards automatically (Nintendo mark, credits, EarthBound splash). No button press advances them and held buttons are not consumed as cartridge confirmation.
- **Selector art cache:** `tools/port/launcher_art.py` imports only Mother 1+2 selector graphics/logo slices (not its program/cartridge as a runtime base) from `build/inputs/Mother 1+2 (Japan).gba` (CRC32 `0x0a44569c`) once, then caches verified bytes in `build/native/selector-art.bin` (CRC32 `0x80198ff0`). Subsequent builds can reuse the cache without the Japanese cartridge present.
- **Selector preferences:** the selector stores/reads two 16-byte preference records tagged `MOTSEL128` at SRAM `0x0e007f00` (outside both 8 KiB game partitions). It remembers the last selected title when a valid record exists.
- **US source vs cached outputs:** `tools/port/collection_source.py` expects clean unheadered `EarthBound (USA).sfc` (3,145,728 bytes, CRC32 `DC9BB451`) plus `build/Patches070326.zip` (or `EARTHBOUND`/`TEBC_PATCHES`). When the source is absent, it may reuse previously prepared checksum-verified local patched outputs (`build/01 EBBR.sfc` / `build/02 EBGSB.sfc`); with an explicit source it rebuilds and writes those outputs.
- **Final BPS still outstanding:** release target is one BPS against the user's clean US EarthBound source (both input BPS files specify CRC32 `DC9BB451`). No release patch is generated from the donor-based dev build, and `The EarthBound Collection.gba` / `The EarthBound Collection.bps` are not release artifacts.

## Verified build commands

Run from the repository root unless noted. These are the existing targets relevant to this preview path:

```sh
make -C port contracts
make -C port menu-check reset-thumb-check menu-probe-check
make -C port menu-cart menu-probe-check
make -C port launcher-art-check
```

`menu-cart`/`menu-probe-check` require the local opening image and local menu-art inputs.
`launcher-art-check` requires `build/test.so` (`make build/test.so`) and the local launcher assets.
`check_menu_probe.py` and `check_launcher_art.py` use mGBA through `build/test.so`; they do not write a ROM or `.sav`.

Development-only BPS round trip (not a release/clean-room patcher test): `make collection-patch-check` requires the actual clean US source (no cache-only proof). It encodes a temporary dev-only BPS from clean US source to the standalone native link, applies it with the existing `collection.prepare.apply` reader (separate from the new encoder), byte-compares applied output to the standalone link, then boots/replays in mGBA. Temporary patch/applied files are removed; the report is `build/native/patch-check.fidelity.json`. No release artifact is generated or published.

Optional preview sheets (local, not committed): add `FIDELITY_PREVIEWS=1`
to the commands below. By default the temporary source PNGs are cleaned
up, and only mismatches write a diagnostic image.

- `build/native/launcher-preview.png` (and `selection.png`) from `make -C port launcher-art-check`.
- `build/native/intro-preview.png` from `make -C port menu-probe-check` (Beginnings path).
- `build/native/onett-preview.png` from `make -C port menu-probe-check` (Onett path).
- `build/native/bedroom-preview.png` from the same run (walking west, reaching the door and reversing).
- `build/native/upstairs-preview.png` from the same run (dark landing, lights on, return to the lit bedroom).

Build-time note: `eb_font` in `build/native/eb_menu_art.h` is packed into `eb_font_pts` (2,483 halfwords: 1,242 EBBR + 1,241 EBGSB) plus `eb_font_offsets[2][97]`, saving 19,208 B in `menu-cart.bin` and 19,196 B in `menu-probe.bin` (commit `23ccb85`).

## Manual smoke checklist

Use the standalone development file-menu cartridge in an emulator (`build/native/The EarthBound Collection - File Menu.gba`).
The automated `menu-probe-check` uses the separate test-only `menu-probe.gba` with synthetic in-memory SRAM/seed fixtures; manual smoke should not assume that fixture layout or save data is compatible.
For the local flashcart build/boot notes (HT1, not a hardware pass), see [../hardware-test/README.md](../hardware-test/README.md).

1. **Three timed cards.** Boot the cart. Confirm the Nintendo mark, credits card, and EarthBound splash advance automatically with fades (no button press required; held buttons do not confirm a game).
2. **Selector.** Confirm the selector shows both cartridge labels. `Up`/`Down` swaps selection with the native animation; `A` or `Start` confirms. The chosen title is remembered by the selector preference record (`MOTSEL128`, two 16-byte records at SRAM `0x0e007f00`, outside both 8 KiB game partitions) when valid.
3. **Direct title.** After confirming a game, confirm its native title screen appears directly (Beginnings globe phases animate; Giygas Strikes Back title is static). Press `A` or `Start` once to continue to that game's file menu.
4. **File menu / setup.** Select an empty slot (`Start New Game`). Pick text speed, sound setting, and window flavor. The GBA layout compresses SNES spacing and staggers setup panels to fit 160 lines.
5. **Naming.** On the naming keyboard, `Up` moves the cursor (the automated check confirms only the two cursor patches change). Press `A` on `Don't Care` to fill a suggestion; repeated `A` cycles through that field's suggestions. `Start` accepts/advances as wired by the native menu. `Backspace` and `OK` behave as shown by the keyboard.
6. **Review / intro / preview.** Confirm the review screen shows the selected names/food/thing fields and the `Are you sure?` prompt. `Nope` returns to naming; `Yep` continues.
   - **Beginnings:** the opening roll (Mode 0 BG layers/text window) plays, then the time caption and EBBR room preview appear. D-pad field movement is checked in this specialized room path (not general world movement); B exits to the development party preview. If you reach the verified door/lamp-approach route, the Haunted Lamp encounter swirl is a verified display transition into the first battle command window (recorded local mGBA/host milestone, not hardware). The GBA viewport keeps 1:1 text/enemy/counter pixels by showing 48 source lines starting at y=7, 48 at y=95 and 64 at y=151 (143 on command entry), cropped 8 px on the left. The command window shows the live player name and HP/PP counters, an animated wave, and six-command D-pad navigation (source command graph, not a 3x2 grid); `B` exits to the development preview. Command execution, full fights, audio, and gameplay saves remain gaps. The automated EBBR room/lamp evidence is represented by local preview captures such as `build/native/beginnings-lamp-preview.png` when present (development artifact, not committed).
   - **Giygas Strikes Back:** let all three pans and captions finish. After the earthquake and automatic dismount, hold Left to exit the bedroom. Release during the fade. The upstairs landing lights come on; press Right from the arrival point to return to the lit bedroom. This is field movement through two verified rooms/door transitions only; it is not general script execution, general exits, or a gameplay-save flow.
7. **Return path.** During the scene, `B` exits the scene and returns to the party preview. On the party preview, `B` returns to review. A second confirmation after completion restarts the scene; holding `B` must not dismiss the preview unexpectedly (covered by automated probe evidence). On the file menu, `B` returns to the selector.

## What is saved and what is not

- **Saved by the checked setup path:** slot/settings records written by the native save routines (speed/sound/window/flavor as exercised by setup and tests).
  Copy and erase operate on save-slot records and are checked against the original patch behavior for the synthetic fixture.
- **RAM-only / not saved by this preview:** naming-screen text values are kept in menu RAM for party initialization/preview.
  The menu-to-party check confirms the cart/SRAM bytes are unchanged across confirmation/preview. Field movement in the specialized EBBR/EBGSB room previews does not create gameplay-save records.
- **Not saved / not implemented:** gameplay progress, world state, party progression beyond the preview initialization, battle state, audio state, and any post-preview script continuation. The verified EBBR swirl leads into a first battle command window (live name/HP/PP, animated wave, six-command D-pad navigation, `B` exit to preview; recorded local mGBA/host evidence only). Command execution, full fights, audio, and gameplay saves are not implemented.
  The preview screen is explicit: "Gameplay not ported. B: Review".

## Viewport crop and native layout

The SNES source frames are 256x224; the GBA viewport is 240x160. Checks crop source captures to `(8, 32, 248, 192)` (240x160 centered at 8,32).

### Beginnings opening roll (`eb_intro_video.c`, `beginnings`)

- Mode 0 BG0/BG1/BG2. `DISPCNT` enables BG0/BG1/BG2 during the scene (`0x0700` while active).
- VRAM: stars tiles at `0x06000000` (`intro_stars`), clouds at `0x06001000` (`intro_clouds`), BG0 text map at `0x0600E000` (screen block 28), BG1/BG2 maps at `0x0600E800` (blocks 29/30, 2048 halfwords).
- Text tiles: 8 slots of 64 tiles at `0x06004000` (512-tile window, tile 512 used for gaps). Complete 32-tile-wide, two-tile-high rows are DMA'd into the rolling slot for the next line. The 30 text rows are deduplicated in first-use order (17 unique rows, 14 shared blank rows; blank VBlank DMA copies still run), saving 26,556 bytes in each development binary (commit `3f5f23f`).
- BG control: `BG0CNT=0x1C04`, `BG1CNT=0x1D01`, `BG2CNT=0x1E02`.
- Blend: `BLDCNT=0x0442` (additive BG1+BG2, BG0 opaque text), `BLDALPHA=0x1010`.
- Scroll: BG0 VOFS follows `32+y`; BG1/BG2 centered at `(8,32)` with BG1 HOFS/VOFS `8+y`/`33-y/2`, BG2 `8+y`/`33-y`. Star layer moves vertically at half nebula speed; both wrap at 256.
- Fade: palette colors are scaled during start/end frames; blend mode is not switched to hardware brightness fade.

### Onett flyover (`eb_intro_video.c`, `onett`)

- Mode 4 bitmap for caption cards; Mode 0 BG0 8bpp tilemap for the map shots (`BG0CNT=0x5880`, 64x32 tiles, screen blocks 24/25).
- Map tiles are loaded to `0x06000000` (`onett_tiles`) per shot. Rows are streamed into `0x0600C000`/screen-block ring (`map_row` selects the 64-tile row for the 512x256 hardware ring).
- Camera uses fixed-point 16.16 displacement (`distance`) specialized to the three shot records; no world simulation or player movement while the camera owns the viewport.
- Caption text is rendered into Mode 4 scratch at `0x02020000` (240x16), cleared, then DMA'd to `0x06000000 + 240*(103-32)` before display; palette entry 0 is black and entry 1 is the caption color.
- The caption name substitution uses the `08 01` runtime name marker (`onett_captions` data).

## Per-title test coverage

### Automated (local mGBA / host checks)

Counts below distinguish development evidence kinds: **synthetic** checks use the test-only `menu-probe.gba` with injected in-memory SRAM/seed/growth fixtures (no `.sav`/ROM written; `--restart` carries only the SRAM bus snapshot), while **standalone** checks use the button-only `menu-cart` cartridge with no overlay/injected save. Fidelity reports count frame **comparisons** (including live/reference checks) separately from unique compared PNGs; B-button navigation/cancellation is distinct from saving (copy/erase/setup confirmation write save records; naming/review/preview B paths do not imply a save).

- `make -C port menu-check`: host-side file-menu trace for both verified images (`ebbr`/`ebgsb`), including file rows, copy, confirmed erase, and setup paths against traced patch behavior.
- `make -C port reset-thumb-check`: standalone Thumb reset/save/menu checks (development harness, not a cartridge).
- Shared playback order (`tools/port/scene_checks.py`): `Playback.advance(keys, frames)` presses `keys` once, then advances exactly `frames` GBA frames (positive `frames` required). `beginnings_roll()` presses A only on the first three frames while synchronizing to Mode 0 (`DISPCNT==0x700`) within 12 frames, then advances by source intro timing deltas.
- `make -C port menu-probe-check` (`tools/port/check_menu_probe.py`, synthetic `menu-probe.gba` fixture):
  - opens the test-only probe cartridge in mGBA and injects synthetic SRAM/seed/growth fixtures in memory; the `--restart` path carries only the SRAM bus snapshot to a fresh process.
  - checks both launcher choices and synthetic SRAM isolation/prefix behavior.
  - verifies copy/delete/restart behavior and retained-row restart case (save-affecting operations) and setup choices (speed/sound/window).
  - exercises naming flow; B/Nope navigation returns through naming/review without treating naming as a saved gameplay record.
  - **Beginnings:** 29 source crops compared, reports one-step additive-color differences (835 in the recorded baseline), then preview/B/restart behavior.
  - **Onett:** three pans and captions matched against 24 source crops; then custom six-byte house-caption test (replaces the default name with `AAAAAA`, replays confirmation, compares the house-caption frame to a live source capture made through actual inputs).
  - **Bedroom/door (EBGSB):** 19 scripted room crops (`ROOM_SAMPLES`, actual `len(ROOM_SAMPLES)`) and 131 D-pad-driven walk/return crops (93 west, 38 return) plus 8 door-transition crops. The static 64×64 collision ring feeds one native step per VBlank. BG1 wraps through two screen blocks; BG0 displays a centered actor. Only the westward walk, stop and reversal are visually checked; `menu-check` separately compares map decisions in all eight directions.
  - **Historical milestone (pre-EBBR room/swirl):** probe 221 comparisons covering all 218 generated PNGs plus live EBGSB name substitution; both synthetic restart checks passed.
  - **Latest recorded milestone (`collection-check`, local):** probe 916 comparisons, all EBBR 730/730 and EBGSB 183/183 PNGs compared; both restart checks passed. This includes the EBBR post-roll room/door/lamp-approach/swirl transition evidence; it is still synthetic-fixture development evidence, not hardware or whole-game acceptance.
- `make -C port launcher-art-check` (`tools/port/check_launcher_art.py`, standalone `menu-cart` cartridge):
  - verifies automatic Nintendo/credits/splash cards and selector swap/art in mGBA.
  - **Historical milestone (pre-EBBR room):** same boot verified EBBR six globe phases/loop, 29 roll references (835 one-step pixels), unchanged review SRAM, selector return via all five EBBR fields/B-back path, original 18-frame swap, EBGSB setup without touching the EBBR partition, EBGSB title/bedroom/landing/return, and unchanged SRAM from review through return (no overlay/injected save). Recorded totals: 50 standalone frame comparisons (EBBR 35/EBGSB 15 in that run).
  - **Latest recorded milestone (`collection-check`, local):** standalone 745 comparisons. 151 consecutive EBBR transition frames matched exactly on both links in the swirl milestone; EBGSB upstairs route remained verified. B-button navigation exits are distinct from gameplay saves. No hardware/power-cycle claim.

### Manual / not automated

- Real GBA hardware timing, audio, LCD edge behavior, and input feel.
- Full controller-path coverage beyond the automated key sequences.
- Save behavior across real power cycles on hardware.
- Non-synthetic/legacy SRAM images and any compatibility/migration behavior not explicitly tested.

## Source-to-native table

Script/data addresses identify patch bytes or script locations; they are not CPU entry points unless listed as a CPU contract.
M/X widths are 8/16-bit register widths at the verified entry state.

| Source address / symbol | M | X | DBR | PBR | Native handling | Notes |
|---|---:|---:|---:|---:|---|---|
| `$C1:86B1` `eb_intro_foreground` | 16 | 16 | `$7E` | `$C1` | `eb_intro_start` (foreground specialization) | New-game foreground only. Specialized to EBBR `0xF3FEBE` / EBGSB `0xC7DE2B` paths; not a general script interpreter. |
| `$C1:86B1` `eb_intro_nested_ebbr` (nested EBBR call) | 16 | 8 | `$7E` | `$C1` | represented by the specialized EBBR foreground path | Nested EBBR call enters with X=8 while the outer foreground entry is M16/X16. The native code does not execute 65816 code; it preserves the verified continuations. |
| `$C4:9D6A` `eb_intro_scene_ebbr` | 16 | 16 | `$7E` | `$C4` | `eb_intro_start` records EBBR BG pair; `beginnings` loads BG tiles/maps | `A=1` selects the nonzero background pair (`bg_a=0x0122`, `bg_b=0x0121`). Scene load is an explicit barrier (`eb_intro_loaded`). |
| `$C4:9D1E` `eb_intro_scroll_ebbr` | 16 | 16 | `$7E` | `$C4` | `eb_intro_scroll` | 8.8 fixed-point `+0x40` scroll, high-byte change increments `scroll_y`, wraps at `0x2000` for the 32px segment, advances to `EB_INTRO_TEXT` at segment end. |
| `$C0:75DD` `eb_queue_take` (verified kind-8 dequeue) | 16 | 16 | `$7E` | `$C0` | `eb_queue_take` + `eb_intro_loaded` (EBBR post-roll guard / EBGSB WORLD_LOAD) | Native guards: reject null, `read>=4`, `read==write` (empty), or kind/full-32-bit-script mismatch (including bank byte) with no writes. On success clears `pending`, sets `current=kinds[read]`, advances `read=(read+1)&3`; does not clear slots, test pending, or advance write. **EBBR post-roll projection:** after the verified scene/scroll has completed (`foreground==0xF3FEBE`, `scroll_y==30*32`, `scroll==0`), `eb_intro_loaded` takes kind 8 / script `0xF3FFA6` and sets `resume=0xF3FFA6`/`EB_INTRO_FADE` only; it does not execute the `$F3:FFA6` flag program or intervening script effects. Menu-check traces show fixed review-clock schedules: naming/RNG confirm +220 reaches dequeue at +705, artwork confirm +200 reaches dequeue at +706 (not searched). **EBGSB cold-map projection:** only when `phase==EB_INTRO_WORLD_LOAD` and flag 18 is clear, it takes kind 8 / script `0xC5E70B`, sets flags 469/11, records `resume=scripts[slot]+6`, and enters `EB_INTRO_FADE`; it stops before `1F EB FF 06` and does not execute the queued script. |
| `$C2:165E` `eb_intro_flag` | 16 | 16 | `$7E` | `$C2` | `eb_intro_set_flag` | One-based flag ID over 59-byte prefix (1..472). Value 0 clears; any nonzero 16-bit value sets. Native bounds/null guard is a safety check, not a claimed SNES branch. Extracted and unit-tested across all 472 one-based IDs including `$0100`, zero-byte success, null/out-of-range guards, and rejected alternate-map branch preservation (commit `cb606df`). |

Data/script addresses (not CPU entry-state contracts):

- EBBR continuations/data: `$F3:FEC3` (caller continuation), `$F3:FED3` (resume after scene command), `$F8:AD65` scene text command address / `$F8:AD64..` script bytes used by build-time art extraction.
- EBGSB queued script: `$C5:E70B` (queued event script address; native code only checks/advances the verified cold-map state before `0x1FEBFF06`).
- EBGSB foreground script: `$C7:DE2B` (specialized foreground identity).

## Gaps and unimplemented behavior

- **EBBR post-roll projection (not script execution):** `eb_intro_start`/`eb_intro_loaded` handle verified scene-load/scroll setup and the post-roll kind-8 handoff projection for `$F3:FFA6`. The `08` call to `$F3:FED0`/`1F 41 02` behavior and the `$F3:FFA6` flag program are represented by fixed continuations/state/barriers, not by executing script bytes. The fixed +220 naming/RNG and +200 artwork review clocks are traced schedule evidence, not a general timer model.
- **EBBR room/door/lamp/battle boundary:** the post-roll room, first-door/lamp-approach route, Haunted Lamp swirl, and first battle command window are specialized verified display/movement/event projections (recorded local mGBA/host evidence). Field movement in that room is not a general world/NPC/script engine; door dispatch is limited to the verified traced case. The battle command window shows the live player name and HP/PP counters, an animated wave, and six-command D-pad navigation with `B` exit to the development preview; command execution, full fights, battle scripts/actions, audio, gameplay saves, and post-battle script execution are not implemented.
- **EBGSB state versus display:** the native path verifies/advances the cold-map `$C5:E70B` queue/flag state (`$C0:75DD` dequeue guards, flags 469/11, resume) and then renders a specialized three-shot Onett flyover display plus specialized bedroom/upstairs movement. It does **not** execute the queued script past the verified state and does **not** implement the full `$C5:E711` flyover/state machine or general world/display interaction.
- **Not implemented:** other upstairs exits, field commands, general movement outside these verified rooms/routes, audio playback, gameplay saves/load of post-intro gameplay, object/NPC/world simulation, and general event-script execution. EBGSB room evidence does not establish EBBR room behavior and vice versa.
- **Hardware checks not done here:** no real GBA hardware run, no hardware audio/timing/joypad latency validation, no power-cycle save test on hardware. mGBA checks are development evidence only. For the local HT1 flashcart build notes, see [../hardware-test/README.md](../hardware-test/README.md) (not a hardware pass).

Do not claim the EBBR `$F3:FFA6` flag program or the EBGSB `$C5:E70B` script has executed past the verified state.
