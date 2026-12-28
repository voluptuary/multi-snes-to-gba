#include "eb_file_menu.h"

// SRC: $C1:ED5B | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static uint32_t refresh(eb_file_menu_t *menu)
{
    menu->screen = EB_FILES;
    menu->empty_mask = 0;
    for (uint16_t i = 0; i < EB_SAVE_SLOTS; ++i) {
        if (!eb_file_row(menu->cart, menu->game, i, &menu->rows[i]))
            return EB_MENU_ERROR;
        if (!menu->rows[i].occupied)
            menu->empty_mask |= 1u << i;
    }
    return EB_MENU_STAY;
}

uint32_t eb_menu_open(eb_file_menu_t *menu, volatile uint8_t *cart,
                      uint32_t game, const uint8_t *prefix)
{
    if (!menu || !cart || !prefix || game > EB_GAME_EBGSB)
        return EB_MENU_ERROR;
    menu->cart = cart;
    menu->prefix = prefix;
    menu->game = (uint8_t)game;
    menu->selected = 0;
    menu->cursor = 1;
    menu->held = 0;
    return refresh(menu);
}

// SRC: $C1:F805 | ENTRY M=8 X=16 | DBR=$7E PBR=$C1
uint32_t eb_menu_choose(eb_file_menu_t *menu, uint32_t option)
{
    /* REP #$31 widens A and clears carry. Consume the selection result,
     * not raw keys. Equality branches use Z; no arithmetic flags escape. */
    if (!menu)
        return EB_MENU_ERROR;
    switch (menu->screen) {
    case EB_FILES:
        if (!option || option > EB_SAVE_SLOTS)
            return EB_MENU_ERROR;
        menu->selected = (uint8_t)(option-1);
        if (!menu->rows[menu->selected].occupied)
            return EB_MENU_NEW;
        menu->screen = EB_ACTIONS;
        return EB_MENU_STAY;
    // SRC: $C1:F07E | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
    case EB_ACTIONS:
        switch (option) {
        case EB_CANCEL: return refresh(menu);
        case EB_CONTINUE: return EB_MENU_LOAD;
        case EB_COPY:
            if (!menu->empty_mask)
                return EB_MENU_ERROR;
            menu->screen = EB_COPY_TO;
            return EB_MENU_STAY;
        case EB_DELETE:
            menu->screen = EB_CONFIRM_ERASE;
            return EB_MENU_STAY;
        case EB_SETUP: return EB_MENU_SETUP;
        default: return EB_MENU_ERROR;
        }
    // SRC: $C1:F14F | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
    case EB_COPY_TO:
        if (!option)
            break;
        if (option > EB_SAVE_SLOTS || !(menu->empty_mask & (1u << (option-1))) ||
            !eb_slot_copy(menu->cart, menu->game, menu->selected, option-1))
            return EB_MENU_ERROR;
        return refresh(menu);
    // SRC: $C1:F2A8 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
    case EB_CONFIRM_ERASE:
        if (!option)
            break;
        if (option != 1 || !eb_slot_erase(menu->cart, menu->game, menu->selected, menu->prefix))
            return EB_MENU_ERROR;
        return refresh(menu);
    default:
        return EB_MENU_ERROR;
    }
    menu->screen = EB_ACTIONS;
    return EB_MENU_STAY;
}

/* Native navigation adapter, not a lift of the console input scanner.
 * Hidden options retain their IDs but never receive the cursor. */
static uint8_t options(const eb_file_menu_t *menu)
{
    switch (menu->screen) {
    case EB_FILES: return 0x0e; /* 1..3 */
    case EB_ACTIONS: return menu->empty_mask ? 0x1e : 0x1a; /* omit 2 if full */
    case EB_COPY_TO: return (uint8_t)(menu->empty_mask << 1);
    case EB_CONFIRM_ERASE: return 3; /* No first, then Yes */
    default: return 0;
    }
}

/* Native GBA key adapter, not a lifted SNES input scanner.
 * One active-high sample per frame; caller owns debounce/repeat policy. */
uint32_t eb_menu_keys(eb_file_menu_t *menu, uint16_t keys)
{
    enum { A = 1, B = 2, RIGHT = 16, LEFT = 32, UP = 64, DOWN = 128 };
    if (!menu || !options(menu))
        return EB_MENU_ERROR;
    const uint16_t pressed = keys & ~menu->held;
    menu->held = keys;
    if (pressed & (A | B)) {
        if ((pressed & B) && menu->screen == EB_FILES)
            return EB_MENU_STAY;
        const uint8_t before = menu->screen;
        uint32_t result = eb_menu_choose(menu, (pressed & B) ? EB_CANCEL : menu->cursor);
        if (menu->screen != before) {
            const uint8_t mask = options(menu);
            menu->cursor = 0;
            while (menu->cursor < EB_SETUP && !(mask & (1u << menu->cursor)))
                ++menu->cursor;
        }
        return result;
    }
    const uint8_t horizontal = menu->screen == EB_ACTIONS;
    const uint16_t previous = pressed & (horizontal ? LEFT : UP);
    const uint16_t next = pressed & (horizontal ? RIGHT : DOWN);
    if (!!previous != !!next) {
        const uint8_t mask = options(menu);
        int16_t i = menu->cursor;
        do {
            i += next ? 1 : -1;
        } while (i >= 0 && i <= EB_SETUP && !(mask & (1u << i)));
        if (i >= 0 && i <= EB_SETUP)
            menu->cursor = (uint8_t)i;
    }
    return EB_MENU_STAY;
}
