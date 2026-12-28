#ifndef EB_FILE_MENU_H
#define EB_FILE_MENU_H

#include "eb_save.h"

enum { EB_FILES, EB_ACTIONS, EB_COPY_TO, EB_CONFIRM_ERASE };
enum { EB_CANCEL, EB_CONTINUE, EB_COPY, EB_DELETE, EB_SETUP };
enum { EB_MENU_STAY, EB_MENU_NEW, EB_MENU_LOAD, EB_MENU_SETUP, EB_MENU_ERROR };

typedef struct {
    volatile uint8_t *cart;
    const uint8_t *prefix;
    eb_file_row_t rows[EB_SAVE_SLOTS];
    uint8_t game, screen, selected, empty_mask;
} eb_file_menu_t;

/* Caller retains the initialized cartridge and patch prefix. */
uint32_t eb_menu_open(eb_file_menu_t *menu, volatile uint8_t *cart,
                      uint32_t game, const uint8_t *prefix);
/* Source option IDs: files/targets 1..3, actions 1..4, confirmation
 * 0=no/1=yes. Zero cancels a submenu. NEW/LOAD/SETUP are handoffs. */
uint32_t eb_menu_choose(eb_file_menu_t *menu, uint32_t option);

#endif
