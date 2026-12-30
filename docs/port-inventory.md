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
| `$C0:75DD` | `eb_intro_dequeue_ebgsb` | 16 | 16 | `$7E` | `$C0` | verified |
| `$C4:9D1E` | `eb_intro_scroll_ebbr` | 16 | 16 | `$7E` | `$C4` | verified |

Notes: `$C2:165E` is cited multiple times (prepare/start/loaded paths) and has one ledger contract (M16/X16). `$C1:86B1` is cited with two distinct ledger rows (outer foreground M16/X16, nested EBBR M16/X8); the native code specializes the verified path and does not execute script bytes. Native adapters/guards include `eb_intro_set_flag` bounds/null guard (safety guard, not a claimed SNES branch) and explicit load/scroll barriers; no general event-script interpreter is implemented.

## `port/gba/eb_intro_video.c` (GBA intro display harness)

**File:** `port/gba/eb_intro_video.c`

**Exported C functions**
- `void eb_intro_video(eb_intro_t *intro, const uint8_t *name);`

**`// SRC:` addresses cited**

None (`// SRC:` comments are not present in this file). Script/data addresses appear in comments for context (e.g. `$C4:9DD6`, `$C4:999B`) but are not CPU entry-state `// SRC:` contracts.

Notes: native GBA Mode 0/Mode 4 display specialization. It renders the Beginnings additive BG/scrolling text preview and the specialized three-shot Onett flyover/caption cards; it is not a lifted SNES PPU/script engine and does not simulate world/player movement or execute queued script bytes past the verified intro state.

## Standalone link and build-time inputs (non-`// SRC:`)

- `port/gba/crt0.s`: standalone GBA startup (ROM header space, register/VRAM/OAM clear, IWRAM/EWRAM copy/clear, calls `main`).
- `port/gba/gba.ld`: standalone ROM link layout (`0x08000000` ROM, IWRAM/EWRAM sections, no donor cartridge image).
- `tools/port/menu_probe.py`: links `menu-cart` (standalone dev cart) or `menu-probe` (test-only fixture image) with the same native modules; `--cart` embeds patched-build prefixes/markers/seeds, while probe expects injected synthetic fixtures.
- `tools/port/launcher_art.py`: converts only Mother 1+2 selector graphics/logo slices into `build/native/eb_launcher.h`; imports source data once from `build/inputs/Mother 1+2 (Japan).gba` (CRC32 `0x0a44569c`) and caches verified bytes as `build/native/selector-art.bin` (CRC32 `0x80198ff0`).
- `tools/port/collection_source.py`: prepares/reuses checksum-verified US patched SNES outputs (`build/01 EBBR.sfc`, `build/02 EBGSB.sfc`) from clean unheadered US EarthBound (`DC9BB451`) + `build/Patches070326.zip`; does not create the final release BPS.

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

Verification split (prior development evidence, Astra's runs; not rerun by this doc update): `menu-check` 696 map decisions; `menu-probe-check` 18 scripted room + 18 walking + 8 door samples; `launcher-art-check` standalone button-only test (`efc3eb7`) four references (`giygas-title-0.png`, `onett-ref-3950.png`, `door-ref-300.png`, `door-ref-444.png`) and unchanged SRAM from review through return. No hardware, power-cycle, or whole-game acceptance implied. If cited, EBGSB `$C0:449B`, `$C0:5B7B`, `$C0:7526` and `$C0:6ACA` are M=16 X=16 DBR=$7E PBR=$C0; `$CF:0615`/`$CF:04DA` are data.
