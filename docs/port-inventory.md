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

Notes: `$C2:165E` is cited multiple times (prepare/start/loaded paths) and has one ledger contract (M16/X16). `$C1:86B1` is cited with two distinct ledger rows (outer foreground M16/X16, nested EBBR M16/X8); the native code specializes the verified path and does not execute script bytes. `$C0:75DD` `eb_queue_take` is a verified guarded dequeue helper used by two intro projections (not a general event engine): native guards reject null, `read>=4`, `read==write` (empty), or kind/full-32-bit-script mismatch (including bank byte) with no writes; on success it clears `pending`, sets `current=kinds[read]`, advances `read=(read+1)&3`, and does not clear slots, test pending, or advance write.

Cold launch/dequeue is title-specific (both projected, neither is a general script path): `eb_intro_start` enqueues EBBR kind 8 script `0xF3FFA6` (`F3:FFA6`) or EBGSB kind 8 script `0xC5E70B` (`C5:E70B`) after the corresponding cold-setup steps. `eb_intro_loaded` projects the EBBR post-roll cold queue only when `started` is clear, `scroll_y==30*32` and `scroll==0` (kind 8, script `0xF3FFA6`; sets `resume=0xF3FFA6` and enters `EB_INTRO_FADE`, no EBGSB flag/position effects). It projects the EBGSB cold-map dequeue only for EBGSB when `started` is clear and flag 18 is clear (kind 8, script `0xC5E70B`; sets flags 469/11, records `resume=scripts[slot]+6`, enters `EB_INTRO_FADE`). Keep EBBR/EBGSB traces distinct: menu-check traces show fixed review-clock schedules where the +220 naming/RNG confirm reaches dequeue at +705 and the +200 artwork confirm reaches dequeue at +706 (traced schedule evidence, not a general timer model). Native adapters/guards also include `eb_intro_set_flag` bounds/null guard (safety guard, not a claimed SNES branch) and explicit load/scroll barriers; no general event-script interpreter is implemented.

## `port/eb_sprite` (native OBJ configuration/OAM adapter; no gameplay binding)

**Files:** `port/eb_sprite.h`, `port/eb_sprite.c`

**Exported C functions**
- `uint32_t eb_sprite_mode_decode(uint8_t select, eb_sprite_mode_t *out);`
- `uint32_t eb_sprite_native_configure(eb_sprite_state_t *state, uint8_t select);`
- `uint32_t eb_sprite_oam_record(const eb_sprite_mode_t *mode, const eb_sprite_request_t *request, uint16_t out[4]);`

**Source evidence (not a flag-ledger entry)**
- `$C0:8D92` body (both verified images): `PHP; SEP #$20; STA $000E; STA.l $002101; PLP; RTL` (stores A.low to DBR-relative `$000E`, then to PPU OBJ-select `$2101`). Static C0 callers: `$C0:8046` and `$C0:996B` load `$0062` before `JSL $C0:8D92` (HiROM trace: M16/X16 at both calls, M8/X16 at the two stores, PBR `$C0`; see `docs/native-sprite-hardware.md`).
- Runtime SNES9x watches (both verified images, from reset) observed the first reachable writes at `$C0:8D95` (`$7E:000E`, value `$61`) then `$C0:8D98` (`$00:2101`, value `$61`) in the same NTSC VBlank frame/VCount (EBBR frame 61/VCount 238; EBGSB frame 60/VCount 235), DBR `$7E`, PBR `$C0`, M8/X16. The runtime `$61` caller is unidentified; the static `$62` callers are not runtime-confirmed. No `docs/flag-ledger.tsv` row exists and no complete entry contract is inferred.

**Native adapter scope (tested, limited)**
- Supports only source OBSEL size selectors 1 (`$61`, 8x8/32x32) and 2 (`$62`, 8x8/64x64), mapped to GBA square OAM sizes; unsupported selectors reject without mutating state/output.
- `eb_sprite_native_configure` stores `source_obsel` before the decoded mode (ordered native-state effect); it does not model/write SNES `$2101` or a PPU register bus.
- `eb_sprite_oam_record` builds one GBA OAM record from a decoded mode/request; it is not a converted-sprite resolver and does not publish objects on a gameplay route.
- Checks (prior local evidence, not rerun here): `python3 -m unittest -v tools.port.test_eb_sprite` (5 tests), `python3 -m tools.port.check_sprite_source` (both verified images), `python3 -m tools.port.check_sprite_link` (both linked menu/probe images, including corrupted-large-size negative control). `make collection-check` passed in the same worktree after linking this adapter.
- Not verified/implemented: compiler call binding, per-title converted sprite tile/base resolution, reachable gameplay route publication, source-vs-linked display comparison for this effect, runtime caller identity, or full OBJ behavior. Separate from full gameplay coverage.

**$C0:B039 color math (investigated, unsupported)**
- Static helper present in both patches: `SEP #$20; STA.l $002130; TXA; STA.l $002131; REP #$20; RTL` (A.low then X.low to SNES color-math registers). Two direct C2 call sites (`$C2:DD28`, `$C2:DD69`) prepare A=`$0000`, X=`$003F`.
- Source write watches from reset over 2,000 frames found no writes from this helper in either patch (tested reset route only). No color-math binding added. This does not prove the registers are unused and does not imply GBA blending equivalence.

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

## Source, patch, and rebuild instructions (development)

Source of truth: `tools/port/collection_source.py`, `tools/port/collection_delta.py`, `tools/port/bps.py`, `tools/disasm/hirom.py`, `Makefile` (`collection-source`/`collection-rom`/`collection-patch-check`/`collection-dev-patch`/`collection-check-start`).

- **Clean US source (explicit):** unheadered North American `EarthBound (USA).sfc`, 3,145,728 bytes, CRC32 `DC9BB451`. Default local path is `build/inputs/EarthBound (USA).sfc` (`EARTHBOUND` overrides). ROMs/archives are local inputs only (not committed).
- **Patch inputs:** `build/Patches070326.zip` (`TEBC_PATCHES` overrides) must contain `01 EBBR.bps` and `02 EBGSB.bps`. `collection_source.prepare()` validates BPS header/patch CRC and the expected source/target CRC32s (`DC9BB451` -> `51BC901B` EBBR, `F096A9AD` EBGSB) before use.
- **Fresh rebuilds vs reuse:** with a clean US source present (or `EARTHBOUND` explicitly set), `prepare()` applies both BPS patches and writes verified `build/01 EBBR.sfc` / `build/02 EBGSB.sfc`. Without an explicit source and without the default source file, it reuses existing local patched outputs only when their bytes/CRCs match; it does not fabricate missing outputs.
- **Banked vs flat Asar products:** `HiROMEmitter.rebuild(folder, asar, banked=...)` emits a fresh Asar project and verifies the assembled image is byte-identical to the input image. Banked collection rebuilds (`collection_source.rebuild`, `banked=True`) write `main.asm`, per-bank `bankC0..asm` includes, and `unclassified.bin` under `build/collection/<game>/`. Flat single-image rebuilds (`banked=False`, compiler path) write `source.asm` and `data.bin`.
- **Local inputs to build patched images / native dev outputs:** rebuilding patched SNES images needs the clean US source (or already-verified local patched outputs for reuse mode) plus `build/Patches070326.zip`. Asar is needed for `collection_source.rebuild`/`--asar` verification and for native-compiler Asm paths. The standalone native dev cartridge link (`make -C port menu-cart` / `collection-rom`) needs the ARM toolchain, Python deps, and the build-time artwork/selector inputs documented above; it does not require the untracked `collection/` prototype.
- **Local inputs to apply the development BPS:** applying `build/native/collection-dev.bps` needs only the clean North American SNES EarthBound source and the BPS file as data inputs, plus a BPS patcher. The included reader works with no external patcher: `python3 -I tools/port/bps.py "build/inputs/EarthBound (USA).sfc" build/native/collection-dev.bps build/collection-dev.gba` (output path must not already exist). This does not need the untracked `collection/` prototype, Asar, or the ARM toolchain.
- **When the development patch is cleared/kept:** `make collection-check-start` (run by `collection-check`) removes `build/native/collection-check.json` and `build/native/collection-dev.bps`, so a new full check clears any previous development patch. `make collection-patch-check` (`collection-rom` + `build/test.so`, requires an actual clean US source) runs the BPS round trip and mGBA replay without retaining a new patch. `make collection-dev-patch` runs `collection-check` first, then saves `build/native/collection-dev.bps` only after the round-trip/replay passes.
- **Release patch requirement (explicit):** planned release is a single `The EarthBound Collection.bps` against the clean North American SNES EarthBound source. The development BPS is local, ignored by Git, and limited to implemented gameplay; no release patch is available.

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

## Isolated native audio budget probe (host-only, synthetic)

Source of truth: `port/gba/eb_audio.h`, `port/gba/eb_audio.c`, `tools/port/audio_probe.c`, `tools/port/check_audio.py`, `Makefile` (`collection-audio-check`), and the "Native audio transport and stereo budget probe" PROGRESS entry.

| Item | Evidence / meaning |
|---|---|
| Command | `make collection-audio-check` (requires `build/test.so` / mGBA dev library and ARM toolchain). It builds `build/native/audio-probe.elf/.bin` from `tools/port/audio_probe.c` with the existing CRT/linker, then runs `python3 -m tools.port.check_audio`. |
| JSON report | `build/native/audio-probe.json` (`comparison_report`). Records ROM SHA-256 and per-mode frames/pairs/peak cycles/late count/channel peaks. |
| ARM mixer | `eb_pcm_mix` (`port/gba/eb_audio.c`) is `section(".iwram.c"), target("arm"), noinline`. It mixes `EB_PCM_VOICES=8` 16.16 PCM voices into `EB_PCM_SAMPLES=304` signed 8-bit samples per frame. Stereo mixes left/right gains separately; mono averages gains before clipping (`left+right`) and writes only the left buffer. |
| PCM buffer layout | `eb_pcm_voice_t`: PCM pointer, 16.16 `phase`/`step`/`length` (whole-buffer loop), signed `left`/`right` gains (256 = unity). `eb_pcm_frame_t`: `left[304+32]` and `right[304+32]` int8, 4-byte aligned. Probe places frames/noise in EWRAM (`.ewram`); mixing uses the static IWRAM accumulators in `eb_audio.c`. |
| Clocks | Timer 0 clocks samples: `IO(0x100)= -924`, `IO(0x102)=0x80` (304 samples * 924 cycles = one 280,896-cycle field). Probe counts mix time with Timer 2/3 cascade (`IO(0x10a)=0x80`, `IO(0x10e)=0x84`) read as a 32-bit cycle value. |
| DMA / transport | `eb_pcm_swap` disables FIFO DMA enables (`IO(0xc6)=IO(0xd2)=0`), then DMA1 feeds FIFO A / DMA2 feeds FIFO B (`src=samples`, `dst=0x040000a0+4*channel`, control `0xb6400004`: enable, 32-bit, FIFO/special repeat). `eb_pcm_start` waits for VCOUNT==175 (20 samples after VBlank) so FIFO refills straddle the swap without reading ahead, then starts Timer 0. `eb_pcm_stop` clears timer/DMA/sound control. |
| Synthetic isolation | Isolated test cartridge only (not linked into the collection). Eight looping synthetic PCM sources are LCG-generated noise (`seed=1; seed*1664525+1013904223`) with deterministic per-voice step/gain. No game ROM audio data, music engine, or SPC path. |
| Continuity check | `check_audio.py` requires active mode, nonzero frame, no late flag, peak cycles in `(0, FRAME)`, and frame counter increment by exactly 1 across measured 64-frame runs; output cadence must be `64*FRAME/512` pairs and per-frame pair count 548 or 552. |
| Stereo/mono check | Modes: 1 left, 2 right, 3 stereo, 4 mono. Left/right isolation requires the unused channel peak <= 1 and active peak > 512. Stereo requires channels to differ. Mono averages before clipping and routes FIFO A to both speakers; check requires left==right output and active peaks. |
| Guard/stop/deadline checks | 32 guard bytes after each 304-sample channel (`0x7f`) must remain unchanged (no out-of-buffer writes). After stop, DMA1/2 control high bits and Timer 0 run bit must be clear and output silent. Deadline: `late` when mix elapsed >= 280,896 cycles; checked as zero. |
| Prior measured results (emulator only) | PROGRESS recorded `make collection-audio-check` passed in mGBA: 64 measured fields per mode, 35,112 resampled output pairs. Peak stereo 105,563 cycles (37.6%), mono 88,893 (31.6%); no missed deadlines in that workload. These are prior local-emulator measurements, not a hardware budget certification. |
| Stereo decision rule (from AGENTS.md) | Preserve stereo and mono choices while stereo fits the GBA budget. If measured gameplay load shows stereo breaks frame pacing, input response, or continuous audio, use mono only for the collection and update both games' initial setup and existing-file settings together so players are never offered an unavailable mode; then test forward/back navigation, existing save compatibility, both output channels, and the timing improvement. Do **not** remove stereo based on this isolated test. |
| Not verified | Actual game audio/music/SFX content, SPC sequencing/effects, combined frame load with gameplay/rendering, input latency under audio+gameplay load, and physical GBA/cart output/timing. Neither title plays audio yet. |

## Automatic comparison and failure diagnosis (host-only)

Source of truth: `tools/port/recompile.py`, `tools/port/native_leaf.py`, `tools/port/compile_field.py`, `tools/port/routine_probe.py`, `tools/port/check_field.py`, `tools/port/check_live.py`, `tools/port/fidelity.py`, `tools/port/scene_checks.py`, `tools/port/onett_art.py`. All commands run from the repository root unless noted.

**Automatic test discovery / reproduction:** routine discovery is automatic in `make collection-recompile` (`tools.port.recompile.discover` scans direct calls in the traced HiROM graph and keeps only supported M16/X16 leaves it can lower; exclusions/reasons are recorded in `build/native/recompile.json`). Live route/caller discovery is driven by `tools.port.check_live` watches over fixed title routes from known anchors (`REQUIRED` counts are per-game minima for those routes, not whole-game coverage). Generated movement/visual branches come from `tools.port.walk_paths.paths()` / `check_walk_video.py` (64 direction pairs x 18 fields per game, from a fresh route-local start state). Reproduce a failure with the narrowest command that owns it (`python3 -m unittest -v tools.port.test_live` for synthetic live-trace regressions, `python3 -m unittest -v tools.port.test_native_leaf` for compiler/probe ABI regressions, `make collection-recompile`, `make -C port field-check`, `python3 -m tools.port.check_live`, `make -C port menu-probe-check` / `launcher-art-check`), then rerun the full gate `make collection-check` (`REFRESH=1` only when capture inputs/references intentionally changed). Keep the failing case and fix the shared compiler/converter/HAL/comparison rule at its source.

**Shared compiler (`tools/port/snes_to_gba.py`, host-only):** `python3 -m tools.port.snes_to_gba --rom <patched.sfc>` (or `--asm <main.asm>` with `--rom` or `--sha256`; `--require <hex>` repeatable) compiles one unheadered US EarthBound FastROM HiROM at a time. It assembles/decompiles to a fresh byte-exact Asar reconstruction, traces direct targets, and lowers supported bounded M16/X16 call graphs to C/ARM7TDMI Thumb. Output is a single-image object bundle under `build/ports/earthbound-us-dc9bb451/<input-sha256>/objects/` (`source.asm`, `data.bin`, `rebuilt.sfc`, `native.c/.h/.o/.elf/.bin`, `report.json`); the ELF/bin is host-callable and is **not a cartridge**. `report.json` records direct targets, generated callees, transitive unit hashes, unresolved code, uncompiled vectors, and SNES9x comparison counts.

- **Single-image objects vs paired development link:** default `snes-native`/`snes_to_gba.py` builds only the selected image's objects. `--collection-dev` is an explicit existing two-game development backend: it accepts only an exact verified EBBR or EBGSB rebuild (`reset_contracts.verified_images()`), otherwise fails closed with "no collection HAL for this revision; native objects only". For a selected verified revision it writes `build/ports/.../collection-dev/collection-dev.gba`, links the existing HAL/launcher assets, requires generated `eb_random_draw`/`eb_bounded_roll` symbols, checks the party binding on the actual link, then boots/replays launcher+opening checks in a disposable save dir (shorter than `collection-check`). It does **not** make a new hack a game cartridge, does **not** handle reset/interrupts/indirect calls/hardware effects, and is not whole-game compilation.
- **Transitive unit hash:** `plan()` stores `source_sha256` (original routine bytes) and `unit_sha256` = SHA-256 of the emitted code plus each transitive callee's `unit_sha256`. A table or callee change invalidates callers even when caller instruction bytes are identical.
- **Generated party binding:** `compile_field.party_header()` specializes the generated RNG/roll call graph (`$C0:8E9A`, `$C0:915B`, `$C0:9231`, `$C4:5F7B`; same expected slots/callee set) to native party state (`eb_random_draw`/`eb_bounded_roll` persist `random`/`auxiliary`). Both verified revisions must agree; a different compiled party module fails closed. This is a bounded binding checked by `check_party`, not general gameplay/runtime coverage.
- **Shared-return watch groups:** `check_live.watch_batches()` reserves the anchor and each linked entry/return pair under SNES `MAXWATCH`, then batches automatic probes by common epilogue (`end`) because entering a suffix by fallthrough does not push a new return address. Linked routines take precedence over isolated probes at the same address; linked and isolated probe passes are reported separately.
- **Automatic probes vs linked state checks vs end-to-end playback:** automatic probes are isolated Thumb leaves compared against SNES9x (test-only; harness-supplied entry state, not a gameplay caller contract). Linked state checks run in the actual linked cartridge path (`field-check` synthetic/generated inputs; `check_live` direct live JSR/JSL caller/return comparisons, with persistent ring/event-state checks). End-to-end playback is mGBA frame replay (`menu-probe-check`/`launcher-art-check`/`collection-check`) comparing exact sampled frames/ticks to per-title references. Passing one class does not imply the others or whole-game acceptance.

| Component | Command / entry point | Local report / artifact | What it proves (demonstrated only) |
|---|---|---|---|
| Automatic routine discovery + compiler (test-only) | `make collection-recompile` (`python3 -m tools.port.recompile`) | `build/native/recompile.json` (status, per-game decoded bytes/issues/direct targets/exclusions/reasons, selected automatic leaves/cases, patch SHA-256, Thumb digest); generated test binaries `build/native/{ebbr,ebgsb}-routines.*` | Lowers supported M16/X16 forward-branch leaves to C, compiles ARM7TDMI Thumb, and compares A/X/Y, N/V/Z/C and bound scalar words against SNES9x. Private-frame probes model the frame/PLD path; frameless probes model `REP #$31` entry (carry cleared, N/V/Z preserved) and no PLD. Cases include decoded thresholds and bounded rectangular lookups. **Test-only isolated calls**: the harness supplies entry state. `isolated_candidates` are heuristic matches outside the decoded graph, not verified live callers. |
| Field bindings (linked gameplay inputs) | `python3 -m tools.port.compile_field` (also run by recompile and both native links) | `build/native/eb_field.h`, `build/native/field-build.json` (patch SHA-256, sectors, table bytes, record counts, routine entries) | Compiles normal-walk direction/collision leaves (`$C0:404F`, `$C0:54C9`), folds queue accesses (`$C0:64E3/6537/654E`) into typed native arrays and packs per-patch sector map objects from `$D0:0000` in source order. Cartridge links use native Thumb; the ROM-free host baseline keeps small equivalents. |
| SNES9x host harness | `tools/port/routine_probe.py` `source_calls` (used by recompile/check_field/check_live) | Failures surface in `recompile.json` / `field-check.json` / `live-calls.json` error text | Runs the original routine in an in-memory SNES9x reset shim (binary arithmetic, DBR=$7E, D=$1D00) against the rebuilt SFC (`tools.emu.frontend.Emulator`). Isolated entry/return ABI only; not a gameplay caller contract, not live P-flag/side-effect coverage. |
| Thumb probes / linked-cartridge field checks (per-link synthetic inputs) | `make -C port field-check` or `python3 -m tools.port.check_field` (also inside `make collection-check`) | `build/native/field-check.json` (status, standalone/probe digests, per-game patch SHA-256, directions/surfaces/objects/misses/doors/queue/interactions/filters) | Loads both linked ROMs (`menu-cart`/`menu-probe`) via `routine_probe.Cartridge`, verifies linked payload bytes match the ELF image, then compares Thumb `eb_walk_direction`/`eb_field_direction`, `eb_field_surface`, `eb_map_object`, queue head/event operations, door interaction, and queue filter against SNES9x on **generated synthetic inputs** (pad/pending products, 4,096 ring cells, sector/object probes, generated queue/door/filter cases). **Map-object lookup is not destination/script execution**: a door argument/type match is a lookup/dispatch-input result only; destination transfer, NPC/event scripts, and post-door gameplay remain separate work. |
| Live caller/return comparisons (direct JSR/JSL, linked + isolated probes) | `python3 -m tools.port.check_live` (also inside `make collection-check`) | `build/native/live-calls.json` (status, standalone/probe digests, per-game patch/caller digests, routes, first entries, callers, call counts, linked/unobserved names, event-field/contact/filter evidence) | Replays real routes from fresh SNES boots (EBBR: review anchor + After Roll/Bedroom/Lamp/Swirl/Battle/Target; EBGSB: review anchor + Onett room sample window + Doors/Reexit). Watches actual direct JSR/JSL call/return sites, verifies stacked caller address against the patch, checks M/X/DBR/PBR/binary mode and D/S across the leaf, then compares observed source return state/memory effects with the linked Thumb routine (for field/queue/door/filter routines) or isolated Thumb automatic probe (for selected automatic leaves). **Test-only probes stay isolated** even when called from a live replay; they are not evidence that the routine executes in the GBA game. |
| Generated movement coverage (per-link synthetic inputs, no screen) | `python3 -m tools.port.check_live` (`walk_paths.check_paths`, after linked live route passes) | `build/native/live-calls.json` `walk_paths` (origin, ring SHA-256, routes, fields, outcomes, divergence on failure) | Replays 64 generated direction-pair routes per game (8 input fields, 8 input fields, 2 release fields = 18 fields/route) from a fresh saved SNES route-local state. For each field compares linked Thumb `eb_field_direction` + `eb_walk_field` result `(x,y,moved)` against SNES RAM bytes at `$7E:9875..987C` / `$7E:9885`. Requires no pending interaction and movement bit <= 1. Checks movement/state only, not scripts, doors, exits, NPCs, saves, or screen pixels. |
| Generated visual walk coverage (mGBA vs SNES frames, host-only) | `python3 -m tools.port.check_walk_video` (runs `check_launcher_art` continuous replay first) | `build/native/menu-probe.fidelity.json` / `build/native/The EarthBound Collection - File Menu.fidelity.json` `walk_video` (anchor, review tick, idle fields, fields, routes); per-frame pixel comparison uses normal fidelity diagnostics on mismatch | After the uninterrupted cartridge replay passes, saves temporary in-memory mGBA checkpoints (host-only, not persisted) at the EBBR bedroom / EBGSB walk checkpoints. Replays the same 64 direction-pair routes per game by branching: restore mGBA checkpoint, reload saved SNES state, step one field per input, compare exact 240x160 cropped frames. Continuous button replay comes from the launcher-art check; branches are temporary and never modify source references. Visual comparison is separate from movement-state comparison. |
| Persistent ring / event-state comparisons | `tools/port/check_live.py` `OpeningEvents` + `event_trace.py` samples consumed by mGBA fidelity reports | `live-calls.json` (`event_fields`, `contacts`, `filters`, per-game call evidence); `build/native/menu-probe.fidelity.json` / `build/native/The EarthBound Collection - File Menu.fidelity.json` `event_checks` | `check_live` carries one native queue/ring initialized from cold setup across observed opening contacts (not reseeded from SNES each field) and compares queue/door-latch/title-specific flag snapshots at each field. mGBA button replays separately sample actual IWRAM queue/door/flag bytes from the linked game (36-byte field records) at the same input ticks as pixel checks; missing/truncated/repeated/skipped traces fail. This checks the verified opening events only, not every destination/script. |
| Linked-cartridge frame replays (mGBA images) | `make -C port menu-probe-check` (`tools.port.check_menu_probe`); `make -C port launcher-art-check` (`tools.port.check_launcher_art`); full gate `make collection-check` (`REFRESH=1` forces recapture) | `build/native/menu-probe.fidelity.json`, `build/native/The EarthBound Collection - File Menu.fidelity.json` (`*.fidelity.diff.png` on pixel mismatch); `build/native/scene-assets.json` indexes the shared `scene-frames.zip` by title and checkpoint | Replays fixed relative routes from known scene entries and compares exact sampled GBA frames to per-title SNES references (no adjacent-frame search). `collection-check` also runs recompile, unit tests, host/Thumb checks, scene capture/reuse, field check, launcher-art-check and menu-probe-check. `make collection-patch-check` writes `build/native/patch-check.fidelity.json` for a temporary dev BPS round trip (requires actual clean US source). |

### Generated movement / visual walk coverage (host-only)

`check_walk_video.py` is not the same as `check_launcher_art.py`: the launcher-art check performs the continuous button replay and frame comparisons for the fixed launcher/menu/intro routes (shorter/manual-scope gate for those scenes). `check_walk_video.py` runs that continuous replay first, then captures host-only in-memory mGBA checkpoints and branches both emulators through generated direction-pair routes (`walk_paths.paths()`; 64 routes x 18 fields per game). The branches are temporary (reload saved SNES state / restore mGBA checkpoint per route), do not create new source references, and do not survive the run. Movement-state equivalence (`walk_paths` in `check_live`, no screen) and visual frame equivalence (`check_walk_video`, cropped pixels) are reported separately. Room-specific scroll/pose timing rules observed during these initial-room checks are evidence for those checked rooms only; do not extrapolate them to other maps, exits, or scripts.

### Native-leaf compiler/probe ABI (test-only)

Source of truth: `tools/port/native_leaf.py`, `tools/port/recompile.py`, `tools/port/routine_probe.py`, `tools/port/check_live.py`. These are host-side comparison tools; they do not make a linked-cartridge gameplay claim.

| Topic | Current behavior (code) |
|---|---|
| Private-frame PLD path | `frame_setup` recognizes `REP #$31; PHD; [PHA;] TDC; ADC #-size; TCD; [PLA]` and returns with `PLD` before `RTS/RTL`. Probe ABI passes caller D in `out[0]` (input name `a` is remapped) and models the private-DP frame words. For probe comparison, initial arithmetic flags are modeled as carry=1, overflow=0, N/Z from A (`lower()` private-frame probe path); the source shim uses D=`$1D00` and binary M16/X16, so PLD restores that D (N/Z reflect restored D in the source harness). |
| Frameless REP #$31 path | `frame_setup` accepts only `REP #$31` at entry (no PHD/TDC/ADC/TCD/PLD frame). `lower()` models REP #$31 as clearing carry while leaving N/V/Z alone; probe inputs take N/V/Z from incoming `out[2]` flag bits and force carry=0. Return is the final `RTS/RTL` with no PLD. Frameless leaves are not treated as private-frame leaves. |
| Probe ABI | `probe_leaf` signature is `uint16_t leaf_xxxxxx(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)` (or void return when `returns_a` is false). `bind_probe` binds scalar absolute words to `out[3...]` (read/write slots); probe result writes `out[0]=X`, `out[1]=Y`, `out[2]=packed C/V/N/Z bits`, returns A when applicable. `native_result` checks frame guards and rejects out-of-frame stores. |
| Generated input coverage | `input_pairs` builds compare-boundary/register cases (`EDGES`, CMP/CPX immediate neighbors, and full rectangular interior for the small CMP/BCS/CPX/BCS pattern when `(width+1)*(height+1)<=65536`). `probe_cases` adds independent scalar sweeps per bound word. `compare()` runs those cases; frameless probes also vary incoming C/V/N/Z combinations (`flags` derived from case count) and require >=16 cases. |
| Live watch limits | `check_live.watch_batches` reserves the per-title anchor and every linked entry/return pair once (`MAXWATCH` from `tools.emu.frontend`; capacity `(MAXWATCH-1)//2` for entry+return pairs). It raises if linked calls exceed SNES watch capacity. Remaining automatic probes are watched in batches; linked routines are checked in the live pass, isolated automatic probes are checked in separate batched passes. |
| What is actually linked | Linked cartridge field/queue/door/filter routines come from `compile_field`/`compile_queue` and are present in both development links (`menu-cart`/`menu-probe`) for `field-check` and linked live comparisons. `collection-recompile` also builds isolated Thumb test binaries (`build/native/{ebbr,ebgsb}-routines.*`) for discovered automatic leaves; `check_live` compares those as isolated probes only (`isolated_candidates` are heuristic raw-JSR matches outside the decoded graph, not verified live callers). A passing isolated probe is not evidence the routine executes in the GBA game. |

**Demonstrated coverage (latest PROGRESS evidence, not rerun here):** earlier automatic/compiler milestone: `make collection-recompile` reported isolated automatic leaves `$C0:0434` (both) and `$F8:E29C` (EBBR only), 361 A/X pairs per routine, with large excluded direct-target sets and 33 disassembly issues per game (test-only). Later compiler expansion reported 27,481 generated register/memory comparisons on 12 EBBR leaves and 27,120 on 11 EBGSB leaves, plus 9,836/10,048 field checks respectively (still test-only, no gameplay caller contract). Field synthetic per-link checks: `field-check` matched 19,884 SNES9x results on each linked cartridge in the "automatic routine build..." milestone (EBBR 32 pad, 4,096 ring cells, 1,870 objects/1,016 doors, 3,838 misses; EBGSB 32, 4,096, 2,080/1,072, 3,840 misses), and later door/queue/filter expansion reported 27,104 generated field cases per link (13,144 EBBR / 13,960 EBGSB, including 1,036/1,128 door interactions and 640 filter cases each). Live direct JSR/JSL checks (`check_live`): 1,377 EBBR / 1,440 EBGSB live field calls per link plus 154 EBBR / 1,955 EBGSB test-only automatic Thumb probe calls (counts include repeated calls; not proof those test-only routines execute in the GBA game); later opening-event pass reported 1,378/1,487 live field calls per link and 154/1,960 isolated Thumb calls, with one native ring initialized from cold setup matching 891/595 consecutive source fields per link using observed contact offsets and required filter callers/times. mGBA frame/event evidence: "Running-cartridge event fidelity..." reported 90 unit tests, 27,104 generated field cases per link, 891 EBBR + 595 EBGSB event fields per replay (including staged/applied temporary 217,843-byte BPS), 1,455 image comparisons on each standalone variant and 1,410 on probe, all 1,219/188 title images covered, no loose PNGs. Earlier hardware-refresh milestones reported 71 tests / 1,405 probe / 1,450 standalone+staged comparisons. Physical hardware, gameplay save/resume, audio, and full-game translation remain unverified.

### Failure diagnosis checklist

1. **Identify the failing check and title.** Read the command/report named above. Record cartridge/report name, status/error, and SHA-256 hashes (`patch_sha256`, cartridge/report hashes, manifest/thumb/standalone/probe digests as present). Keep EBBR (`51BC901B`) and EBGSB (`F096A9AD`) evidence separate.
2. **Locate the first divergence.** For routine/field checks: record routine/address or symbol, game, exact input (A/X/pad/cell coordinates/object location), expected vs actual value, and whether the mismatch was in source-vs-Thumb, linked-payload digest, or map lookup. For frame replays: record scene, first divergent tick, reference image name, `different_pixels`/`max_channel_delta`/bounds, and inspect `*.fidelity.diff.png` (expected / actual / magnified delta).
3. **Confirm equivalent inputs.** Use the same rebuilt patch, same route/scene entry, same sample tick, same crop/timing rule, and same title directory. Do not compare EBBR references/routes to EBGSB. Do not search adjacent frames for a better match. Crop/timing exceptions are only those already documented (SNES 256x224 -> centered 240x160 crop `8,32,248,192`; Beginnings roll additive 1-step channel difference; `beginnings_roll` presses A only on the first three sync frames while waiting for `DISPCNT==0x700`, then advances by source intro timing deltas).
4. **Rerun narrowly, then rerun the gate.** Reproduce with the specific command (`collection-recompile`, `make -C port field-check`, `python3 -m tools.port.check_live`, `menu-probe-check`, `launcher-art-check`, or the failing unit test), then rerun `make collection-check` (use `REFRESH=1` only when source references/capture inputs intentionally changed). Keep the failing case as a regression.
5. **Read linked vs isolated probe mismatches correctly.** `field-check` uses per-link **synthetic/generated inputs** against both linked cartridges (`menu-cart` and `menu-probe`); a failure there means the linked Thumb routine disagreed with SNES9x for that generated input or the linked payload digest was wrong. `check_live` uses **direct live JSR/JSL** observations from real routes: a linked-routine failure means the actual observed caller/input/return diverged in the linked cartridge path, while an automatic-probe failure means the isolated test-only Thumb leaf diverged under that observed call (not proof that leaf is linked gameplay). Persistent-ring/event-field failures mean the native queue/door/flag state diverged across observed contacts/fields (or the trace was missing/truncated/repeated/skipped for mGBA event checks). An mGBA image failure is a visual/timing regression at an exact tick; it is separate from routine-level equivalence.
6. **Do not overread door matches.** A door/map-object argument match (`eb_map_object` type/argument, or a door dispatch input/result match) certifies lookup/dispatch-input behavior only. It does **not** certify the destination room, warp side effects, NPC/event script execution, or post-door gameplay.
7. **Fix the cause, not the comparison.** Fix the shared compiler/converter/HAL/comparison rule at its source. **Never loosen tolerances, widen frame search, or use GBA output as a reference.** If a required input/reference is missing or unsupported, fail closed and report it as untested/blocked.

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
