#include "eb_file_menu.h"
#include "eb_reset_state.h"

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
    menu->scratch = 0;
    menu->defaults = menu->widths = 0;
    /* $C0:8121/8127, then the first file selector at $C1:1B26. */
    eb_reset_state_t reset;
    eb_reset_seed(&reset);
    menu->party.random = reset.seed_lo;
    menu->party.auxiliary = reset.seed_hi;
    eb_party_draws(&menu->party, 1);
    return refresh(menu);
}

void eb_menu_name_data(eb_file_menu_t *menu, const uint8_t defaults[490],
                       const uint8_t widths[96])
{
    menu->defaults = defaults;
    menu->widths = widths;
}

static void setup_page(eb_file_menu_t *menu, uint8_t screen)
{
    menu->screen = screen;
    uint8_t value = menu->settings[screen - EB_SPEED];
    menu->cursor = value ? value : (screen == EB_SPEED ? 2 : 1);
    eb_party_draws(&menu->party, 1);
}

uint32_t eb_menu_begin_setup(eb_file_menu_t *menu, eb_slot_image_t *scratch)
{
    if (!menu || menu->selected >= EB_SAVE_SLOTS ||
        menu->screen != (menu->rows[menu->selected].occupied ? EB_ACTIONS : EB_FILES) ||
        !eb_slot_load(menu->cart, menu->game, menu->selected, scratch) ||
        eb_slot_payload_mask(scratch, menu->game) != 3)
        return EB_MENU_ERROR;
    const uint8_t *record = scratch->records[0];
    if (record[EB_SPEED_OFFSET] > 3 || record[EB_SOUND_OFFSET] > 2 ||
        record[EB_WINDOW_OFFSET] > 5)
        return EB_MENU_ERROR;
    menu->scratch = scratch;
    for (uint16_t i = 0; i < 7; ++i)
        for (uint16_t j = 0; j < 10; ++j)
            menu->names[i][j] = 0;
    menu->settings[0] = record[EB_SPEED_OFFSET];
    menu->settings[1] = record[EB_SOUND_OFFSET];
    menu->settings[2] = record[EB_WINDOW_OFFSET];
    setup_page(menu, EB_SPEED);
    return EB_MENU_STAY;
}

// SRC: $C1:F497 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
// SRC: $C1:F616 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
// SRC: $C1:F6E3 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static uint32_t setup_choose(eb_file_menu_t *menu, uint32_t option)
{
    /* Z after the 16-bit selection determines cancel. SEP narrows the
     * store only. Speed skips the save on cancel; sound and window don't.
     * No C/N/V result is consumed by the caller. */
    static const uint8_t limits[] = {3, 2, 5};
    uint8_t index = menu->screen - EB_SPEED;
    if (option > limits[index] || !menu->scratch)
        return EB_MENU_ERROR;
    if (!option && !index) {
        if (!menu->rows[menu->selected].occupied)
            return refresh(menu);
        menu->screen = EB_ACTIONS;
        return EB_MENU_STAY;
    }
    uint8_t old = menu->settings[index];
    if (option)
        menu->settings[index] = (uint8_t)option;
    else if (menu->screen == EB_WINDOW && !old)
        menu->settings[index] = 1;
    if (!eb_slot_settings(menu->cart, menu->game, menu->selected, menu->scratch,
                          menu->settings)) {
        menu->settings[index] = old;
        return EB_MENU_ERROR;
    }
    if (option && menu->screen == EB_WINDOW) {
        if (menu->rows[menu->selected].occupied)
            return refresh(menu);
        menu->screen = EB_NAMING;
        menu->field = menu->line = menu->column = 0;
        menu->lower = 0;
        menu->suggestion = 255;
        /* Close the selectors, then five draws for the first page. */
        eb_party_draws(&menu->party, 6);
    } else {
        setup_page(menu, option ? menu->screen + 1 : menu->screen - 1);
    }
    return EB_MENU_STAY;
}

// SRC: $C1:F805 | ENTRY M=8 X=16 | DBR=$7E PBR=$C1
uint32_t eb_menu_choose(eb_file_menu_t *menu, uint32_t option)
{
    /* REP #$31 widens A and clears carry. Consume the selection result,
     * not raw keys. Equality branches use Z; no arithmetic flags escape. */
    if (!menu)
        return EB_MENU_ERROR;
    switch (menu->screen) {
    case EB_SPEED:
    case EB_SOUND:
    case EB_WINDOW:
        return setup_choose(menu, option);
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
    case EB_SPEED: return 0x0e;
    case EB_SOUND: return 0x06;
    case EB_WINDOW: return 0x3e;
    default: return 0;
    }
}

const uint8_t eb_key_counts[EB_KEY_ROWS] = {11, 11, 11, 12, 4, 3};

uint8_t eb_name_key(uint8_t line, uint8_t column, uint8_t lower)
{
    static const char *const keys[] = {
        "ABCDEFGHI-#", "JKLMNOPQR'~", "STUVWXYZ ./", "0123456789!|", "  ?\x7f"
    };
    if (line >= EB_COMMANDS || column >= eb_key_counts[line])
        return 0;
    uint8_t c = keys[line][column];
    if (lower && c >= 'A' && c <= 'Z')
        c += 'a'-'A';
    return c;
}

// SRC: $C1:E4BE | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static void suggest(eb_file_menu_t *menu)
{
    /* X=field, Y initially $FFFF. CMP #6/BEQ wraps to the first entry.
     * The build expands both patches' strings to ten zero-padded bytes.
     * No arithmetic flags escape; no SRAM writes occur here. */
    if (!menu->defaults)
        return;
    uint8_t choice = menu->suggestion;
    menu->suggestion = choice == 6 ? 0 : (uint8_t)(choice+1);
    const uint8_t *src = menu->defaults + (menu->field*7 + menu->suggestion)*10;
    uint8_t draws = 1; /* $C1:E754 redraw, plus $C4:44EB per insertion. */
    for (uint16_t i = 0; i < 10; ++i) {
        menu->names[menu->field][i] = src[i];
        draws += src[i] != 0;
    }
    eb_party_draws(&menu->party, draws);
}

const eb_party_t *eb_menu_confirm(eb_file_menu_t *menu, const uint8_t seed[80],
                                  const uint8_t growth[15])
{
    if (!menu || menu->screen != EB_REVIEW || !seed || !growth)
        return 0;
    eb_game_seed(&menu->seed, seed);
    menu->review_random = menu->party.random;
    menu->review_auxiliary = menu->party.auxiliary;
    /* Close, review selection and acceptance ($C1:FCE1). */
    eb_party_draws(&menu->party, 3);
    if (!eb_party_init(&menu->party, &menu->seed, growth, menu->game) ||
        !eb_intro_prepare(&menu->intro, menu->game, menu->settings[0]) ||
        !eb_intro_start(&menu->intro)) {
        menu->party.random = menu->review_random;
        menu->party.auxiliary = menu->review_auxiliary;
        return 0;
    }
    menu->screen = EB_INITIALIZED;
    return &menu->party;
}

// SRC: $C1:EC04 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
// SRC: $C1:E57F | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static void naming_keys(eb_file_menu_t *menu, uint16_t pressed)
{
    /* Native alphabet grid. Project traced A-fill limits and padded byte
     * stores. Z rejects empty Start; unsigned bounds replace CPX/BCC.
     * N/V do not escape the editor. */
    const uint8_t ebb = menu->game == EB_GAME_EBBR;
    const uint8_t last = ebb ? 5 : 6;
    if (menu->screen == EB_REVIEW) {
        if (pressed & (16|32))
            menu->column ^= 1;
        if ((pressed & 2) || (menu->column && (pressed & 1))) {
            menu->screen = EB_NAMING;
            menu->field = (pressed & 2) ? last : 0;
            menu->line = menu->column = menu->lower = 0;
            menu->suggestion = 255;
        }
        return;
    }
    if (menu->screen == EB_INITIALIZED) {
        if (pressed & 2) {
            menu->party.random = menu->review_random;
            menu->party.auxiliary = menu->review_auxiliary;
            menu->screen = EB_REVIEW;
        }
        return;
    }
    uint8_t *name = menu->names[menu->field];
    uint8_t limit = ebb && menu->field == 5 ? 10 : 6;
    uint8_t length = 0;
    while (length < limit && name[length])
        ++length;
    if ((pressed & 1) && menu->line == EB_COMMANDS) {
        if (!menu->column) {
            suggest(menu);
            return;
        }
        pressed = menu->column == 1 ? 2 : 8;
    }
    if (pressed & 2) {
        if (length) {
            name[length-1] = 0;
            eb_party_draws(&menu->party, 1);
            return;
        }
        if (!menu->field)
            setup_page(menu, EB_WINDOW);
        else
            menu->field -= ebb && menu->field == 5 ? 2 : 1;
    } else if ((pressed & 8) && length) {
        if (menu->field == last)
            menu->screen = EB_REVIEW;
        else
            menu->field += ebb && menu->field == 3 ? 2 : 1;
    } else {
        /* $C4:44EB on insertion, $C1:E754 on keyboard redraw. */
        if ((pressed & 1) && menu->line == 4 && menu->column < 2) {
            menu->lower = menu->column;
        } else if ((pressed & 1) && length < limit) {
            uint8_t c = eb_name_key(menu->line, menu->column, menu->lower);
            uint16_t width = 0;
            if (ebb && menu->widths) {
                for (uint8_t i = 0; i < length; ++i)
                    width += menu->widths[name[i]-0x50]+1;
                width += menu->widths[c-32]+1;
            }
            if (width <= (limit == 10 ? 56 : 40)) {
                name[length] = c + 0x30;
                eb_party_draws(&menu->party, 1);
            }
        }
        if (pressed & (1|8|16|32|64|128))
            eb_party_draws(&menu->party, 1);
        uint8_t count = eb_key_counts[menu->line];
        if (pressed & 16)
            menu->column = menu->column+1 == count ? 0 : menu->column+1;
        if (pressed & 32)
            menu->column = menu->column ? menu->column-1 : count-1;
        if (pressed & 64)
            menu->line = menu->line ? menu->line-1 : EB_KEY_ROWS-1;
        if (pressed & 128)
            menu->line = menu->line+1 == EB_KEY_ROWS ? 0 : menu->line+1;
        if (menu->column >= eb_key_counts[menu->line])
            menu->column = eb_key_counts[menu->line]-1;
        return;
    }
    menu->line = menu->column = 0;
    menu->lower = 0;
    menu->suggestion = 255;
    /* Three window updates, editor setup and the initial keyboard draw. */
    if (menu->screen == EB_NAMING)
        eb_party_draws(&menu->party, 5);
}

/* Native GBA key adapter, not a lifted SNES input scanner.
 * One active-high sample per frame; caller owns debounce/repeat policy. */
uint32_t eb_menu_keys(eb_file_menu_t *menu, uint16_t keys)
{
    enum { A = 1, B = 2, RIGHT = 16, LEFT = 32, UP = 64, DOWN = 128 };
    if (!menu)
        return EB_MENU_ERROR;
    const uint16_t pressed = keys & ~menu->held;
    menu->held = keys;
    if (menu->screen >= EB_NAMING && menu->screen <= EB_INITIALIZED) {
        naming_keys(menu, pressed);
        return EB_MENU_STAY;
    }
    if (!options(menu))
        return EB_MENU_ERROR;
    if (pressed & (A | B)) {
        if ((pressed & B) && menu->screen == EB_FILES)
            return EB_MENU_STAY;
        const uint8_t before = menu->screen;
        uint32_t result = eb_menu_choose(menu, (pressed & B) ? EB_CANCEL : menu->cursor);
        if (menu->screen != before && menu->screen < EB_SPEED) {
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
        } while (i >= 0 && i <= 5 && !(mask & (1u << i)));
        if (menu->screen >= EB_SPEED && menu->screen <= EB_WINDOW && (i < 0 || i > 5))
            i = next ? 1 : (menu->screen == EB_SPEED ? 3 : menu->screen == EB_SOUND ? 2 : 5);
        if (i >= 0 && i <= 5) {
            menu->cursor = (uint8_t)i;
            eb_party_draws(&menu->party, 1);
        }
    }
    return EB_MENU_STAY;
}
