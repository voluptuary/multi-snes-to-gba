# Native port inventory

Verified source-anchored inventory of the native EarthBound modules currently in `port/`.
This is a developer reference, not gameplay-complete coverage.

Evidence sources: `// SRC:` comments in the listed C files and `docs/flag-ledger.tsv` (authoritative for symbol/M/X/DBR/PBR/status). No widths or contracts are generalized beyond the ledger. No discrepancy was found between `// SRC:` comments and `docs/flag-ledger.tsv` for these modules.

## `port/eb_reset_state` (core reset/bootstrap state)

**Files:** `port/eb_reset_state.h`, `port/eb_reset_state.c`

**Exported C functions**
- `void eb_reset_seed(eb_reset_state_t *state);`
- `void eb_sprite_lists_reset(eb_sprite_lists_t *sprites, uint16_t mode);`
- `void eb_reset_prepare(eb_reset_state_t *state, eb_sprite_lists_t *sprites);`

**`// SRC:` addresses cited**

| Address | Symbol (ledger) | M | X | DBR | PBR | Status |
|---|---|---:|---:|---:|---:|---|
| `$C0:8000` | `eb_reset_init` | 8 | 8 | `$00` | `$C0` | verified |
| `$C0:8B19` | `eb_reset_first_call` | 16 | 16 | `$7E` | `$C0` | verified |
| `$C0:88B1` | `eb_reset_nested_call` | 16 | 16 | `$7E` | `$C0` | lifted |
| `$C0:8B8E` | `eb_reset_queues` | 16 | 16 | `$7E` | `$C0` | verified |

Notes: `$C0:8B19` is cited twice (seed projection and `eb_reset_prepare` cold-start specialization). Native code keeps data projections/selectors (e.g. `callback_selector` is data, not a callable ARM address; sprite lists are game-side, not GBA OBJ attributes) and does not model CPU flags/video/stack side effects.

## `port/eb_save` (SRAM records / startup repair / slot actions)

**Files:** `port/eb_save.h`, `port/eb_save.c`

**Exported C functions**
- `uint32_t eb_file_row(const volatile uint8_t *base, uint32_t game, uint32_t slot, eb_file_row_t *out);`
- `uint32_t eb_slot_payload_mask(const eb_slot_image_t *image, uint32_t game);`
- `uint32_t eb_slot_repair(eb_slot_image_t *image, uint32_t game, const uint8_t *prefix);`
- `uint32_t eb_save_startup(volatile uint8_t *base, uint32_t game, const uint8_t *prefix, eb_slot_image_t *scratch);`
- `uint32_t eb_slot_copy(volatile uint8_t *base, uint32_t game, uint32_t source, uint32_t destination);`
- `uint32_t eb_slot_erase(volatile uint8_t *base, uint32_t game, uint32_t slot, const uint8_t *prefix);`
- `uint32_t eb_slot_load(const volatile uint8_t *base, uint32_t game, uint32_t slot, eb_slot_image_t *out);`
- `uint32_t eb_load_slot(const volatile uint8_t *base, uint32_t game, uint32_t slot, eb_load_slot_t *out);`
- `uint32_t eb_slot_store(volatile uint8_t *base, uint32_t game, uint32_t slot, const eb_slot_image_t *in);`
- `uint32_t eb_slot_settings(volatile uint8_t *base, uint32_t game, uint32_t slot, eb_slot_image_t *scratch, const uint8_t settings[3]);`
- `volatile uint8_t *eb_save_begin(volatile uint8_t *base, uint32_t game);`
- `const volatile uint8_t *eb_save_record(const volatile uint8_t *base, uint32_t game, uint32_t index);`

**`// SRC:` addresses cited**

| Address | Symbol (ledger) | M | X | DBR | PBR | Status |
|---|---|---:|---:|---:|---:|---|
| `$EF:0734` | `eb_record_sum` | 16 | 16 | `$7E` | `$EF` | lifted |
| `$EF:077B` | `eb_record_xor` | 16 | 16 | `$7E` | `$EF` | lifted |
| `$EF:07C0` | `eb_record_integrity` | 16 | 16 | `$7E` | `$EF` | lifted |
| `$EF:05A9` | `eb_save_blank_record` | 16 | 16 | `$7E` | `$EF` | verified |
| `$EF:0825` | `eb_save_slot_pair` | 16 | 16 | `$7E` | `$EF` | verified |
| `$C0:8F2F` | `eb_save_header_compare` | 16 | 16 | `$7E` | `$C0` | verified |
| `$EF:06A2` | `eb_save_copy_record` | 16 | 16 | `$7E` | `$EF` | verified |
| `$C0:8EED` | `eb_save_copy_bytes` | 16 | 16 | `$7E` | `$C0` | verified |
| `$EF:0B9E` | `eb_reset_bank_ef` | 16 | 16 | `$7E` | `$EF` | verified |
| `$C0:8F15` | `eb_reset_save_fill` | 8 | 16 | `$7E` | `$C0` | verified |
| `$EF:0630` | `eb_reset_save_scan` | 16 | 16 | `$7E` | `$EF` | verified |
| `$C0:9032` | `eb_save_stride_product` | 16 | 16 | `$7E` | `$C0` | verified |
| `$EF:0A68` | `eb_load_slot` | 16 | 16 | `$7E` | `$EF` | verified |
| `$C1:ED5B` | `eb_file_menu` | 16 | 16 | `$7E` | `$C1` | verified |
| `$EF:0C15` | `eb_file_copy` | 16 | 16 | `$7E` | `$EF` | lifted |
| `$EF:0BFA` | `eb_file_erase` | 16 | 16 | `$7E` | `$EF` | lifted |
| `$EF:0A4D` | `eb_save_pair` | 16 | 16 | `$7E` | `$EF` | verified |
| `$EF:088F` | `eb_save_block` | 16 | 16 | `$7E` | `$EF` | verified |
| `$EF:0683` | `eb_reset_save_scan` | 16 | 16 | `$7E` | `$EF` | verified |

Notes: `$EF:0825` and `$EF:0B9E` are cited twice (pair repair/slot indexing and startup scan/repair paths). Native adapters/guards include `eb_save_begin`/`eb_save_record` selector validation, `eb_load_slot`/`eb_file_row` projections of staged payload bytes (not full menu state), `eb_slot_store` requiring both payload checks, `eb_slot_settings` preserving per-copy clocks (no live-state writeback), and startup marker handling; these are not claims of full SNES CPU side effects.

## `port/eb_file_menu` (file-menu state machine)

**Files:** `port/eb_file_menu.h`, `port/eb_file_menu.c`

**Exported C functions**
- `uint32_t eb_menu_open(eb_file_menu_t *menu, volatile uint8_t *cart, uint32_t game, const uint8_t *prefix);`
- `void eb_menu_name_data(eb_file_menu_t *menu, const uint8_t defaults[490], const uint8_t widths[96]);`
- `uint32_t eb_menu_begin_setup(eb_file_menu_t *menu, eb_slot_image_t *scratch);`
- `uint32_t eb_menu_choose(eb_file_menu_t *menu, uint32_t option);`
- `uint8_t eb_name_key(uint8_t line, uint8_t column, uint8_t lower);`
- `const eb_party_t *eb_menu_confirm(eb_file_menu_t *menu, const uint8_t seed[80], const uint8_t growth[15]);`
- `uint32_t eb_menu_keys(eb_file_menu_t *menu, uint16_t keys);`
- `extern const uint8_t eb_key_counts[EB_KEY_ROWS];`

**`// SRC:` addresses cited**

| Address | Symbol (ledger) | M | X | DBR | PBR | Status |
|---|---|---:|---:|---:|---:|---|
| `$C1:ED5B` | `eb_file_menu` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:F497` | `eb_choose_speed` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:F616` | `eb_choose_sound` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:F6E3` | `eb_choose_window` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:F805` | `eb_file_loop` | 8 | 16 | `$7E` | `$C1` | verified |
| `$C1:F07E` | `eb_file_actions` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:F14F` | `eb_file_targets` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:F2A8` | `eb_file_confirm` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:E4BE` | `eb_name_suggestion` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:EC04` | `eb_name_page` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:E57F` | `eb_name_edit` | 16 | 16 | `$7E` | `$C1` | verified |

Notes: `eb_menu_keys` is a native GBA key adapter (active-high `KEYINPUT` sample per frame, debounce/repeat policy owned by caller), not a lifted SNES input scanner. `eb_menu_choose` consumes source option IDs/results, not raw keys. Setup/name projections are RAM-only where the source keeps them RAM-only (names are not written to SRAM by this preview path).

## `port/eb_party` (new-game seed / party initialization)

**Files:** `port/eb_party.h`, `port/eb_party.c`

**Exported C functions**
- `void eb_game_seed(eb_game_seed_t *out, const uint8_t table[80]);`
- `void eb_party_draws(eb_party_t *party, uint16_t count);`
- `uint32_t eb_party_init(eb_party_t *party, const eb_game_seed_t *seed, const uint8_t growth[15], uint32_t game);`

**`// SRC:` addresses cited**

| Address | Symbol (ledger) | M | X | DBR | PBR | Status |
|---|---|---:|---:|---:|---:|---|
| `$C1:FD0E` | `eb_new_member` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:FDF6` | `eb_new_world` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C0:8E9A` | `eb_random_byte` | 16 | 16 | `$7E` | `$C0` | verified |
| `$C4:5F7B` | `eb_growth_roll` | 16 | 16 | `$7E` | `$C4` | verified |
| `$C1:D08B` | `eb_stat_growth` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:D109` | `eb_silent_level` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:D8D0` | `eb_member_stats` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:D9E9` | `eb_member_experience` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:D9E9` | `eb_member_experience` | 16 | 16 | `$7E` | `$C1` | verified |

Notes: this is a traced new-game projection (fourth-member silent growth / initial party state), not a general battle/runtime leveling engine. Native bounds reject inputs requiring the unlifted general experience/level loop.

## `port/eb_intro` (new-game intro/event state)

**Files:** `port/eb_intro.h`, `port/eb_intro.c`

**Exported C functions**
- `void eb_queue_event(eb_event_queue_t *queue, uint16_t kind, uint32_t script);`
- `uint32_t eb_queue_take(eb_event_queue_t *queue, uint16_t kind, uint32_t script);`
- `uint32_t eb_intro_set_flag(eb_intro_t *intro, uint16_t id, uint16_t value);`
- `uint32_t eb_intro_prepare(eb_intro_t *intro, uint32_t game, uint32_t speed);`
- `uint32_t eb_intro_start(eb_intro_t *intro);`
- `uint32_t eb_intro_loaded(eb_intro_t *intro);`
- `uint32_t eb_intro_scroll(eb_intro_t *intro);`

**`// SRC:` addresses cited**

| Address | Symbol (ledger) | M | X | DBR | PBR | Status |
|---|---|---:|---:|---:|---:|---|
| `$C0:64E3` | `eb_event_enqueue` | 16 | 16 | `$7E` | `$C0` | verified |
| `$C2:165E` | `eb_intro_flag` | 16 | 16 | `$7E` | `$C2` | verified |
| `$C0:64D4` | `eb_party_ready` | 16 | 16 | `$7E` | `$C0` | verified |
| `$C0:B65F` | `eb_initial_position` | 16 | 16 | `$7E` | `$C0` | verified |
| `$C4:6881` | `eb_intro_schedule` | 16 | 16 | `$7E` | `$C4` | verified |
| `$C4:6594` | `eb_intro_lock` | 16 | 16 | `$7E` | `$C4` | verified |
| `$C1:FEC9` | `eb_intro_speed` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:86B1` | `eb_intro_foreground` | 16 | 16 | `$7E` | `$C1` | verified |
| `$C1:86B1` | `eb_intro_nested_ebbr` | 16 | 8 | `$7E` | `$C1` | verified |
| `$C4:9D6A` | `eb_intro_scene_ebbr` | 16 | 16 | `$7E` | `$C4` | verified |
| `$C0:75DD` | `eb_queue_take` | 16 | 16 | `$7E` | `$C0` | verified |
| `$C4:9D1E` | `eb_intro_scroll_ebbr` | 16 | 16 | `$7E` | `$C4` | verified |

Notes: `$C2:165E` is cited multiple times (prepare/start/loaded paths) and has one ledger contract (M16/X16). `$C1:86B1` is cited with two distinct ledger rows (outer foreground M16/X16, nested EBBR M16/X8); the native code specializes the verified path and does not execute script bytes. `$C0:75DD` `eb_queue_take` is a verified guarded dequeue helper used by two intro projections (not a general event engine): native guards reject null, `read>=4`, `read==write` (empty), or kind/full-32-bit-script mismatch (including bank byte) with no writes; on success it clears `pending`, sets `current=kinds[read]`, advances `read=(read+1)&3`, and does not clear slots, test pending, or advance write. `eb_intro_loaded` uses it for the EBBR post-roll cold queue projection (`kind==8`, `script==0xF3FFA6` at `scroll_y==30*32`/`scroll==0`; sets `resume=0xF3FFA6`/`EB_INTRO_FADE` only) and for the EBGSB cold-map projection (`kind==8`, `script==0xC5E70B`, flag 18 clear; sets flags 469/11, records `resume=scripts[slot]+6`, enters `EB_INTRO_FADE`). Keep EBBR/EBGSB traces distinct: menu-check traces show fixed review-clock schedules where the +220 naming/RNG confirm reaches dequeue at +705 and the +200 artwork confirm reaches dequeue at +706 (traced schedule evidence, not a general timer model). Native adapters/guards also include `eb_intro_set_flag` bounds/null guard (safety guard, not a claimed SNES branch) and explicit load/scroll barriers; no general event-script interpreter is implemented.

## `port/gba/eb_intro_video.c` (GBA intro display harness)

**File:** `port/gba/eb_intro_video.c`

**Exported C functions**
- `void eb_intro_video(eb_intro_t *intro, const uint8_t *name, const eb_member_t *leader);`

**`// SRC:` addresses cited**

None (`// SRC:` comments are not present in this file). Script/data addresses appear in comments for context (e.g. `$C4:9DD6`, `$C4:999B`) but are not CPU entry-state `// SRC:` contracts.

Notes: native GBA Mode 0/Mode 4 display specialization. It renders the Beginnings additive BG/scrolling text preview and, on `EB_INTRO_BATTLE_PENDING`, hands off to `eb_lamp_battle(name, leader)` for the first battle command window; for EBGSB it renders the specialized three-shot Onett flyover/caption cards. It is not a lifted SNES PPU/script engine and does not simulate world/player movement or execute queued script bytes past the verified intro state.

## `port/gba/eb_lamp_battle.c` (EBBR first battle command window)

**File:** `port/gba/eb_lamp_battle.c`

**Exported C functions**
- `void eb_lamp_battle(const uint8_t *name, const eb_member_t *leader);`

**`// SRC:` addresses cited**

| Address | Symbol (ledger) | M | X | DBR | PBR | Status |
|---|---|---:|---:|---:|---:|---|
| `$C0:AF24` | `ebbr_lamp_wave` | 16 | 16 | `$7E` | `$C0` | lifted |

Notes: native GBA battle-entrance/command-window specialization for the verified Haunted Lamp path (not a general battle engine). It draws the encounter UI/name/HP/PP, animates the wave, and supports six-command D-pad navigation with `B` exit. Latest verified target-window functionality (local mGBA/host only, not hardware): from Bash or Check, A opens the single-enemy target window; B restores the original command and a fresh B exits. No attack resolution, Check result, full fights, battle scripts/actions, audio, or gameplay saves. DMA0 lifetime: HBlank-repeat DMA0 reads an incrementing EWRAM line table (`EB_PAGE_BUFFER`) and writes the fixed BG2VOFS destination during the active visible window; `IO(0xba)` is cleared after VBlank each frame to stop DMA0 before the next frame's setup. Shared color helper: `rounded_color` (`eb_video.h`) is used by both `eb_intro_video.c` and `eb_lamp_battle.c` for fade/palette scaling.

## `port/gba/eb_video.h` (shared GBA display/DMA helpers)

**File:** `port/gba/eb_video.h` (header-only inline helpers; no `// SRC:` addresses)

**Exported helpers**
- `eb_vblank()` — polls VCOUNT (`IO(6)`) for the VBlank window (`>=160` then `<160`).
- `eb_blackout()` — sets `BLDY=16` and `DISPCNT=0`.
- `dma3(dest, src, control)` — writes DMA3 source/destination/control (`0x80000000 | control`) with two `nop`s; immediate register helper, no IRQ/completion model.
- `copy16(dest, src, count)` — 16-bit-halfword DMA3 copy; zero `count` is a no-op guard.
- `fill16(dest, value, count)` — stores `value` in a volatile stack halfword (RAM-backed fixed source, not a Game Pak source that would advance) and issues fixed-source DMA3 (`0x01000000 | count`); zero `count` is a no-op guard.
- `rounded_color(c, level)` — shared BGR555 color scaling helper (rounded per-channel multiply, no division); used by `eb_intro_video.c` and `eb_lamp_battle.c` for fade/palette levels.

**Callers (all in `port/gba/`)**
- `eb_launcher.c`: uses `copy16`/`LOAD` for VRAM/palette/map loads plus `eb_vblank`/`eb_blackout` and direct IO writes; no `fill16`, no EWRAM scratch pixel composition, no IWRAM glyph loop.
- `eb_menu_probe.c`: composes Mode 4 byte pixels in EWRAM scratch `EB_PAGE_BUFFER` (`0x02020000`, below save scratch) and DMA3-publishes 9,600 32-bit words (`0x04000000 | (240*160/4)`) to the hidden page before VBlank page flip; uses `fill16`/`copy16` for fills/copies and `eb_vblank`; no IWRAM glyph loop and no Onett display gates.
- `eb_intro_video.c`: uses `copy16`/`fill16`/`eb_vblank` and `EB_PAGE_BUFFER` for caption scratch. `caption_char` is an IWRAM `noinline,long_call` glyph loop (`.iwram` section) that decodes `$C4:999B`-style font bytes, clips to the 240-wide scratch, and writes palette index 1. Onett/Beginnings display gates are code-path checks (not hardware claims): Beginnings runs only for the specialized intro state (`phase==EB_INTRO_SCENE_LOAD`, `bg_a==0x0122`, `bg_b==0x0121`) and exits on B-button poll; Onett flyover waits for Mode 0/Mode 4 DISPCNT transitions, uses `wait_frame()` B-button polls for early exit, and bedroom control/door transitions gate on `wait_frame()` plus specialized room/door state (forced-blank black backdrop while swapping room maps, palette scaling steps, pose/timing branches).

## Standalone link and build-time inputs (non-`// SRC:`)

- `port/gba/crt0.s`: standalone GBA startup (ROM header space, register/VRAM/OAM clear, IWRAM/EWRAM copy/clear, calls `main`).
- `port/gba/gba.ld`: standalone ROM link layout (`0x08000000` ROM, IWRAM/EWRAM sections, no donor cartridge image).
- `tools/port/menu_probe.py`: links `menu-cart` (standalone dev cart) or `menu-probe` (test-only fixture image) with the same native modules; `--cart` embeds patched-build prefixes/markers/seeds, while probe expects injected synthetic fixtures.
- `tools/port/launcher_art.py`: converts only Mother 1+2 selector graphics/logo slices into `build/native/eb_launcher.h`; imports source data once from `build/inputs/Mother 1+2 (Japan).gba` (CRC32 `0x0a44569c`) and caches verified bytes as `build/native/selector-art.bin` (CRC32 `0x80198ff0`).
- `tools/port/collection_source.py`: prepares/reuses checksum-verified US patched SNES outputs (`build/01 EBBR.sfc`, `build/02 EBGSB.sfc`) from clean unheadered US EarthBound (`DC9BB451`) + `build/Patches070326.zip`; does not create the final release BPS.

## Fidelity route/tooling (host-only)

Source of truth: `tools/port/fidelity.py` (`Route`, `Fidelity`), `tools/port/check_menu_probe.py`, `tools/port/check_launcher_art.py`, `tools/port/onett_art.py`, `tools/port/test_fidelity.py`.

- **Route shape:** `Route(game, name, segments, samples)`. `segments` is a tuple of `(frame_count, buttons)`; `buttons` is a `+`-joined SNES-style key string (`a,b,select,start,right,left,up,down,r,l`) or empty for idle. `steps()` yields `(tick, buttons_or_0, keys_mask)` with relative ticks starting at 0 (tick 0 is the first input frame). `samples` must be sorted unique frame indices within the route duration. `capture(emu, folder)` replays on a matching source emulator and saves cropped `folder/{name}-ref-{tick}.png` frames.
- **Shared playback order:** `tools/port/scene_checks.py` `Playback.advance(keys, frames)` presses `keys` once, then advances exactly `frames` GBA frames (`frames <= 0` raises). `beginnings_roll()` presses A only on the first three synchronization frames (up to 12 frames waiting for `DISPCNT==0x700`), then advances by source intro timing deltas.
- **Matching state / adding a route:** start from a known scene entry (e.g. after a specific menu/intro transition or loaded save state), not by searching adjacent frames. Define segments as input holds/counts from that entry, pick fixed sample ticks, capture references from the verified patch source for that same game, then replay the same route in the GBA harness and compare by exact tick. Keep route names/game IDs stable because reference filenames and cache keys use them.
- **Per-title reference keys and patch hashes:** `Fidelity(rom, sources)` expects both verified patch sources (`ebbr`, `ebgsb`) with distinct SHA-256 hashes and loads `build/native/scene-assets.json`. The manifest binds each `<game>/<name>` to its digest. Replays read PNG bytes by digest from `build/native/scene-frames.zip` without extracting files. Timing and palette references stay in `build/native/<game>/`. Missing, changed or wrong-game references fail the check. The capture directory is temporary; set `FIDELITY_PREVIEWS=1` for preview sheets.
- **`checks.select` / cross-game rejection:** set the active title with `checks.select("ebbr"|"ebgsb")` before checking that title's frames. A route whose `route.game` differs from the selected/active game is rejected (`cannot run`), and a live reference cannot validate a different game (`live reference cannot validate ...`). `verify_coverage()` requires every captured PNG for each game to be compared for that same game and reports uncompared/stale references.
- **Diagnostics and tolerance:** mismatches write `<rom>.fidelity.diff.png` (expected/actual/delta strip) and record bounds/max-channel delta in `<rom>.fidelity.json`; comparisons are frame-locked (no adjacent-frame search). The only built-in tolerance is the additive EBBR roll case (`ebbr` + `ebbr-roll`) at 1 channel step after RGB quantization; other comparisons are strict.
- **Cache refresh:** `tools/port/menu_probe.py scene_assets()` regenerates `build/native/scene-assets.json` and derived scene assets when manifest inputs/outputs are missing, stale, corrupt, or `--refresh` is requested. Inputs include verified patch image hashes, Pillow version, selected Snes9x core hash, and the hashes of `tools/emu/frontend.py`, `tools/port/menu_art.py`, `tools/port/intro_art.py`, `tools/port/onett_art.py`, and `tools/port/fidelity.py`; outputs are hash-checked before reuse.
- **CLI names (current):** `python3 -m unittest tools.port.test_fidelity` (host-only route/fidelity/cache regressions), `make -C port menu-probe-check` (`tools.port.check_menu_probe`), `make -C port launcher-art-check` (`tools.port.check_launcher_art`), `make -C port menu-cart`, `make -C port contracts`. `check_menu_probe.py --restart` is an internal fresh-process SRAM carryover check used by the probe flow; it is not a standalone make target.

## Automatic comparison and failure diagnosis (host-only)

Source of truth: `tools/port/recompile.py`, `tools/port/native_leaf.py`, `tools/port/compile_field.py`, `tools/port/routine_probe.py`, `tools/port/check_field.py`, `tools/port/fidelity.py`, `tools/port/scene_checks.py`. All commands run from the repository root unless noted.

| Component | Command / entry point | Local report / artifact | What it proves (demonstrated only) |
|---|---|---|---|
| Automatic routine discovery + compiler (test-only) | `make collection-recompile` (`python3 -m tools.port.recompile`) | `build/native/recompile.json` (status, per-game decoded bytes/issues/direct targets/exclusions/reasons, selected automatic leaves/cases, patch SHA-256, Thumb digest); generated test binaries `build/native/{ebbr,ebgsb}-routines.*` | Discovers direct call targets in each verified HiROM disassembly, lowers supported M16/X16 private-DP forward-branch leaves to C (`native_leaf.py`), compiles ARM7TDMI Thumb, and compares A on 361 A/X input pairs per routine against SNES9x. **Test-only isolated calls**: the harness supplies entry state; no gameplay caller contract or live flag outputs. Excluded direct targets remain outside automatic selection until understood. |
| Field bindings (linked gameplay inputs) | `python3 -m tools.port.compile_field` (also run by recompile and both native links) | `build/native/eb_field.h`, `build/native/field-build.json` (patch SHA-256, sectors, table bytes, record counts, routine entries) | Compiles shared normal-walk direction/collision leaves (`$C0:404F` normal style/no pending interaction, `$C0:54C9`) and packs per-patch sector map objects from `$D0:0000` in source order. Cartridge links use native Thumb; the ROM-free host baseline keeps small equivalents. |
| SNES9x host harness | `tools/port/routine_probe.py` `source_calls` (used by recompile/check_field) | Failures surface in `recompile.json` / `field-check.json` error text | Runs the original routine in an in-memory SNES9x reset shim (binary arithmetic, DBR=$7E, D=$1D00) against the rebuilt SFC (`tools.emu.frontend.Emulator`). Isolated entry/return ABI only; not a gameplay caller contract, not live P-flag/side-effect coverage. |
| Thumb probes / linked-cartridge field checks | `make -C port field-check` or `python3 -m tools.port.check_field` (also inside `make collection-check`) | `build/native/field-check.json` (status, standalone/probe digests, per-game patch SHA-256, directions/surfaces/objects/misses/doors) | Loads both linked ROMs (`menu-cart`/`menu-probe`) via `routine_probe.Cartridge`, verifies linked payload bytes match the ELF image, then compares Thumb `eb_walk_direction`, `eb_field_surface`, and `eb_map_object` against SNES9x on generated inputs. **Map-object lookup is not destination/script execution**: it identifies type/argument (door hit is a lookup result); destinations/NPC/event scripts remain separate work. |
| Linked-cartridge frame replays | `make -C port menu-probe-check` (`tools.port.check_menu_probe`); `make -C port launcher-art-check` (`tools.port.check_launcher_art`); full gate `make collection-check` (`REFRESH=1` forces recapture) | `build/native/menu-probe.fidelity.json`, `build/native/The EarthBound Collection - File Menu.fidelity.json` (`*.fidelity.diff.png` on pixel mismatch); `build/native/scene-assets.json` indexes the shared `scene-frames.zip` by title and checkpoint | Replays fixed relative routes from known scene entries and compares exact sampled GBA frames to per-title SNES references (no adjacent-frame search). `collection-check` also runs recompile, unit tests, host/Thumb checks, scene capture/reuse, field check, launcher-art-check and menu-probe-check. `make collection-patch-check` writes `build/native/patch-check.fidelity.json` for a temporary dev BPS round trip (requires actual clean US source). |

**Demonstrated coverage (PROGRESS, not rerun here):** `make collection-recompile` reported isolated automatic leaves `$C0:0434` (both) and `$F8:E29C` (EBBR only), 361 A/X pairs per routine, with large excluded direct-target sets and 33 disassembly issues per game (test-only). `make collection-check` passed 58 unit tests and 19,884 direct comparisons per linked cartridge: EBBR 32 pad cases, 4,096 ring cells, 1,870 object locations (1,016 doors), 3,838 misses; EBGSB 32, 4,096, 2,080 (1,072 doors), 3,840 misses. Frame replays passed 1,450 (standalone) / 1,405 (probe) mGBA comparisons with all 1,219 EBBR and 183 EBGSB reference images on each link; the only color allowance remains the Beginnings additive roll. Physical hardware, gameplay save/resume, audio, and full-game translation remain unverified.

### Failure diagnosis checklist

1. **Identify the failing check and title.** Read the command/report named above. Record cartridge/report name, status/error, and SHA-256 hashes (`patch_sha256`, cartridge/report hashes, manifest/thumb/standalone/probe digests as present). Keep EBBR (`51BC901B`) and EBGSB (`F096A9AD`) evidence separate.
2. **Locate the first divergence.** For routine/field checks: record routine/address or symbol, game, exact input (A/X/pad/cell coordinates/object location), expected vs actual value, and whether the mismatch was in source-vs-Thumb, linked-payload digest, or map lookup. For frame replays: record scene, first divergent tick, reference image name, `different_pixels`/`max_channel_delta`/bounds, and inspect `*.fidelity.diff.png` (expected / actual / magnified delta).
3. **Confirm equivalent inputs.** Use the same rebuilt patch, same route/scene entry, same sample tick, same crop/timing rule, and same title directory. Do not compare EBBR references/routes to EBGSB. Do not search adjacent frames for a better match. Crop/timing exceptions are only those already documented (SNES 256x224 -> centered 240x160 crop `8,32,248,192`; Beginnings roll additive 1-step channel difference; `beginnings_roll` presses A only on the first three sync frames while waiting for `DISPCNT==0x700`, then advances by source intro timing deltas).
4. **Rerun narrowly, then rerun the gate.** Reproduce with the specific command (`collection-recompile`, `make -C port field-check`, `menu-probe-check`, `launcher-art-check`, or the failing unit test), then rerun `make collection-check` (use `REFRESH=1` only when source references/capture inputs intentionally changed). Keep the failing case as a regression.
5. **Fix the cause, not the comparison.** Fix the shared compiler/converter/HAL/comparison rule at its source. **Never loosen tolerances, widen frame search, or use GBA output as a reference.** If a required input/reference is missing or unsupported, fail closed and report it as untested/blocked.

## `port/gba/eb_launcher.c` (standalone launcher/startup)

**File:** `port/gba/eb_launcher.c`

**Exported C functions / entry points**
- `int main(void);` (standalone entry target after `port/gba/crt0.s`)

**`// SRC:` addresses cited**

None (`// SRC:` comments are not present in this file).

Notes: standalone GBA startup/selector flow. It shows three automatic timed cards (Nintendo mark, credits, EarthBound splash), then a selector where Up/Down swaps and A/Start confirms. It stores/reads two 16-byte `MOTSEL128` preference records at SRAM `0x0e007f00` (outside both 8 KiB game partitions) and loops `select_game -> eb_open_game`. Only selector graphics/presentation are imported from Mother 1+2 art slices via `build/native/eb_launcher.h`; neither the Japanese program/cartridge nor its ROM is linked as a runtime base.

## `port/gba/eb_menu_probe.c` (GBA file-menu/preview harness)

**File:** `port/gba/eb_menu_probe.c`

**Exported C functions / entry points**
- `void eb_open_game(uint32_t game);` (called by standalone launcher; returns to selector when file menu exits)

**`// SRC:` addresses cited**

None (`// SRC:` comments are not present in this file).

Notes: native development harness for the standalone file-menu cartridge (`menu-cart`) and the test-only probe fixture (`menu-probe`). It shows a direct title screen (A/Start continues), then draws the Mode 4 menu, routes input through `eb_menu_keys`, calls native save/party/intro APIs, and invokes `eb_intro_video` for previews. `B` on the file menu returns to the launcher selector. The EBGSB dev path also includes specialized bedroom/upstairs door handling (D-pad movement from frame 3925 in the traced path, `B` exit to preview, first upstairs exit lighting change and lit return) but is not a general gameplay loop, ROM interpreter, or full world/NPC/script engine. The cart build uses patched-build prefixes/markers/seeds; the probe build uses injected synthetic EWRAM fixtures (`PMBE` token). No real SRAM persistence beyond checked development flows.

## Post-intro status and remaining unported subsystems

| Subsystem | Status | Reference |
|---|---|---|
| EBBR post-intro path | Specialized dev preview only (roll/party preview; no playable world loop) | [docs/collection-intros.md](collection-intros.md), [docs/collection-checklist.md](collection-checklist.md) |
| EBGSB playable bedroom + upstairs landing | Specialized dev milestone (D-pad movement, `B` exit to preview, first lighting change, lit return) | [docs/collection-intros.md](collection-intros.md), [docs/collection-checklist.md](collection-checklist.md) |
| EBGSB upstairs door pair / first light change | Specialized only (not general door/script execution) | [docs/collection-intros.md](collection-intros.md) |
| Other exits, field commands, general world/NPC logic | Unported | [docs/collection-intros.md](collection-intros.md) |
| Gameplay saves / progression beyond preview | Unported | [docs/collection-intros.md](collection-intros.md) |
| Battle engine | Unported | [docs/collection-intros.md](collection-intros.md) |
| SPC700 audio / music/SFX playback | Unported | [docs/collection-intros.md](collection-intros.md) |
| Real-hardware / power-cycle / whole-game acceptance | Not performed / not accepted | [docs/collection-checklist.md](collection-checklist.md) |

Verification split (prior development evidence, Astra's runs; not rerun by this doc update). Synthetic vs standalone: `menu-probe-check` is the synthetic `menu-probe.gba` fixture (injected in-memory SRAM/seed/growth; restart carries only SRAM bus snapshot), while `launcher-art-check` is the standalone button-only `menu-cart` cartridge (no overlay/injected save). Comparisons vs unique PNGs: fidelity counts frame comparisons separately from unique compared PNGs. B-cancellation vs saving: B navigation/backout (review/naming/file-menu/preview exit paths) is distinct from save-affecting copy/erase/setup confirmation; unchanged-SRAM checks are called out where evidenced.

- `menu-check`: 696 map decisions.
- `menu-probe-check` (synthetic): 19 scripted room + 131 walking/return + 8 door samples (`len(ROOM_SAMPLES)==19`, `WALK`, `RETURN`, `DOORS` in `tools/port/onett_art.py`); recorded probe milestone reported 221 comparisons covering all 218 generated PNGs plus live EBGSB name substitution; both synthetic restart checks passed.
- `launcher-art-check` (standalone, recorded milestone, not the earlier aborted standalone EBBR run): same boot verified EBBR six globe phases/loop, 29 roll references (835 one-step pixels), unchanged review SRAM, selector return via B-back path, original 18-frame swap, EBGSB setup without touching the EBBR partition, EBGSB title/bedroom/landing/return, and unchanged SRAM from review through return. Recorded totals: 50 standalone frame comparisons. Historical partial smoke (`efc3eb7`) is not the current coverage claim.

No hardware, power-cycle, or whole-game acceptance implied. If cited, EBGSB `$C0:449B`, `$C0:5B7B`, `$C0:7526` and `$C0:6ACA` are M=16 X=16 DBR=$7E PBR=$C0; `$CF:0615`/`$CF:04DA` are data.
