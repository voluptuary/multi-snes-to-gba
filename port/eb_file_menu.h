#ifndef EB_FILE_MENU_H
#define EB_FILE_MENU_H

#include "eb_save.h"
#include "eb_party.h"
#include "eb_intro.h"

enum { EB_FILES, EB_ACTIONS, EB_COPY_TO, EB_CONFIRM_ERASE,
       EB_SPEED, EB_SOUND, EB_WINDOW, EB_NAMING, EB_REVIEW, EB_INITIALIZED };
enum { EB_CANCEL, EB_CONTINUE, EB_COPY, EB_DELETE, EB_SETUP };

enum { EB_MENU_STAY, EB_MENU_NEW, EB_MENU_LOAD, EB_MENU_SETUP, EB_MENU_ERROR };

typedef struct {
    volatile uint8_t *cart;
    const uint8_t *prefix;
    eb_file_row_t rows[EB_SAVE_SLOTS];
    uint8_t game, screen, selected, empty_mask;
    uint8_t cursor;
    uint16_t held;
    eb_slot_image_t *scratch;
    uint8_t settings[3];
    /* Fixed-width patch bytes; a full six-byte name need not end in zero. */
    uint8_t names[7][10];
    uint8_t field, column, line;
    uint8_t lower, suggestion;
    const uint8_t *defaults, *widths;
    eb_game_seed_t seed;
    eb_party_t party;
    eb_intro_t intro;
    uint16_t review_random, review_auxiliary;
} eb_file_menu_t;

/* Caller retains the initialized cartridge and patch prefix. */
uint32_t eb_menu_open(eb_file_menu_t *menu, volatile uint8_t *cart,
                      uint32_t game, const uint8_t *prefix);
void eb_menu_name_data(eb_file_menu_t *menu, const uint8_t defaults[490],
                       const uint8_t widths[96]);
/* Source option IDs: files/targets 1..3, actions 1..4, confirmation
 * 0=no/1=yes. Zero cancels a submenu. NEW/LOAD/SETUP are handoffs. */
uint32_t eb_menu_choose(eb_file_menu_t *menu, uint32_t option);

/* Consume a NEW or SETUP handoff. Keep scratch available through setup. */
uint32_t eb_menu_begin_setup(eb_file_menu_t *menu, eb_slot_image_t *scratch);
/* RAM-only review confirmation. The menu owns the returned preview. */
const eb_party_t *eb_menu_confirm(eb_file_menu_t *menu, const uint8_t seed[80],
                                  const uint8_t growth[15]);

enum { EB_KEY_ROWS = 6, EB_COMMANDS = 5 };
extern const uint8_t eb_key_counts[EB_KEY_ROWS];
uint8_t eb_name_key(uint8_t line, uint8_t column, uint8_t lower);

/* GBA adapter: pass active-high KEYINPUT bits once per frame. Cursor
 * contains the source option ID, not an index into a compressed list. */
uint32_t eb_menu_keys(eb_file_menu_t *menu, uint16_t keys);

#endif
