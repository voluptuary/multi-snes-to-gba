/* Development file menu shared by the host overlay and standalone link. */
#include "../eb_file_menu.h"
#include "eb_probe_font.h"
#ifdef EB_MENU_CART
#include "eb_menu_prefix.h"
#endif

#define IO(offset) (*(volatile uint16_t *)(0x04000000u + (offset)))
static volatile uint16_t *const map = (volatile uint16_t *)0x06008000;

extern void __real_opening(uint32_t game);

static void text(uint16_t x, uint16_t y, const char *s)
{
    while (*s)
        map[y * 32 + x++] = (uint16_t)(*s++ - ' ');
}

static void name_text(uint16_t x, uint16_t y, const uint8_t *name)
{
    for (uint16_t i = 0; i < 10 && name[i]; ++i)
        map[32*y+x+i] = name[i] - 0x30 - ' ';
}

static void number(uint16_t right, uint16_t y, uint32_t value)
{
    do {
        map[32*y+right--] = '0' - ' ' + value%10;
        value /= 10;
    } while (value);
}

static void draw_names(const eb_file_menu_t *m)
{
    static const char *const labels[] = {
        "HERO", "GIRL", "FRIEND", "OTHER FRIEND", "PET", "FAVORITE FOOD", "FAVORITE THING"
    };
    if (m->screen == EB_INITIALIZED) {
        text(2, 5, "PARTY    LV   HP  PP    XP");
        for (uint16_t i = 0; i < 4; ++i) {
            const eb_member_t *member = &m->party.members[i];
            uint16_t y = 7+2*i;
            name_text(2, y, m->names[i]);
            number(12, y, member->level);
            number(17, y, member->hp);
            number(21, y, member->pp);
            number(27, y, member->experience);
        }
        text(2, 15, "GAMEPLAY NOT PORTED");
        text(2, 18, "B REVIEW   NAMES NOT SAVED");
        return;
    }
    if (m->screen == EB_REVIEW) {
        uint16_t y = 5;
        for (uint16_t i = 0; i < 7; ++i) {
            if (!m->names[i][0])
                continue;
            text(2, y, labels[i]);
            name_text(19, y++, m->names[i]);
        }
        text(2, 14, "A CONFIRM");
        text(2, 16, "NAMES NOT SAVED");
        text(2, 18, "B EDIT");
        return;
    }
    text(2, 5, labels[m->field]);
    name_text(2, 7, m->names[m->field]);
    for (uint16_t y = 0; y < EB_KEY_ROWS; ++y)
        for (uint16_t x = 0; x < EB_KEY_COLUMNS; ++x)
            map[32*(9+2*y)+3+2*x] = eb_name_keys[y][x] - ' ';
    text(2+2*m->column, 9+2*m->line, ">");
    text(2, 18, "A ADD  B BACK  START NEXT");
}

static void draw(const eb_file_menu_t *m, uint32_t result)
{
    for (uint16_t i = 0; i < 32 * 20; ++i)
        map[i] = 0;
    text(2, 1, m->game ? "GIYGAS STRIKES BACK" : "EARTHBOUND BEGINNINGS");
#ifdef EB_MENU_CART
    text(2, 3, "FILE MENU - DEVELOPMENT");
#else
    text(2, 3, "FILE MENU - TEST DATA");
#endif
    if (m->screen >= EB_SPEED) {
        static const char *const speed[] = {"FAST", "MEDIUM", "SLOW"};
        static const char *const sound[] = {"STEREO", "MONO"};
        static const char *const flavor[2][5] = {
            {"PLAIN", "SPEARMINT", "TUNA", "MAYO", "GRAPE"},
            {"PLAIN", "MINT", "STRAWBERRY", "BANANA", "PEANUT"}
        };
        if (m->screen >= EB_NAMING) {
            draw_names(m);
            if (result == EB_MENU_ERROR)
                text(2, 14, "INVALID PARTY DATA");
            return;
        }
        const char *const *items = m->screen == EB_SPEED ? speed :
                                   m->screen == EB_SOUND ? sound : flavor[m->game];
        uint16_t count = m->screen == EB_SPEED ? 3 : m->screen == EB_SOUND ? 2 : 5;
        text(2, 5, m->screen == EB_SPEED ? "TEXT SPEED" :
                   m->screen == EB_SOUND ? "SOUND" : "WINDOW STYLE");
        for (uint16_t i = 0; i < count; ++i) {
            if (m->cursor == i+1)
                text(2, 7+2*i, ">");
            text(4, 7+2*i, items[i]);
        }
        text(2, 18, result == EB_MENU_ERROR ? "FILE ERROR" : "A SELECT   B BACK");
        return;
    }
    for (uint16_t i = 0; i < EB_SAVE_SLOTS; ++i) {
        uint16_t y = 6 + i*2;
        const uint8_t list = m->screen == EB_FILES || m->screen == EB_COPY_TO;
        if ((list ? m->cursor-1 : m->selected) == i)
            text(2, y, ">");
        map[y * 32 + 4] = '1' - ' ' + i;
        text(7, y, m->rows[i].occupied ? "SAVED" : "EMPTY");
    }
    if (result != EB_MENU_STAY) {
        text(2, 13, result == EB_MENU_LOAD ? "GAMEPLAY NOT PORTED" : "FILE ERROR");
    } else if (m->screen == EB_ACTIONS) {
        static const char *const labels[] = {"", "CONTINUE", "COPY", "DELETE", "SETUP"};
        text(2, 13, "LEFT / RIGHT");
        text(2, 15, labels[m->cursor]);
    } else if (m->screen == EB_COPY_TO) {
        text(2, 13, "COPY TO EMPTY FILE");
    } else if (m->screen == EB_CONFIRM_ERASE) {
        text(2, 13, "DELETE THIS FILE?");
        text(2, 15, m->cursor ? "  NO   > YES" : "> NO     YES");
    } else {
        text(2, 13, "SELECT FILE");
    }
    text(2, 18, "A SELECT   B BACK");
}

static void setup_text(void)
{
    /* Opening returns forced blank. Replace its 8bpp BG with 4bpp text. */
    volatile uint16_t *tiles = (volatile uint16_t *)0x06000000;
    for (uint16_t i = 0; i < sizeof(eb_font)/sizeof(eb_font[0]); ++i)
        tiles[i] = eb_font[i];
    volatile uint16_t *palette = (volatile uint16_t *)0x05000000;
    palette[0] = 0x2882;
    palette[1] = 0x7fff;
    IO(8) = 0x1000;
    IO(0x10) = IO(0x12) = 0;
}

#ifdef EB_MENU_CART
/* The source formats on a marker mismatch. In this development build
 * refuse unknown nonblank partitions instead of erasing imported saves. */
static uint32_t recognized(const volatile uint8_t *save, uint32_t game)
{
    if (save[EB_SAVE_BYTES-2] == eb_marker[game][0] &&
        save[EB_SAVE_BYTES-1] == eb_marker[game][1])
        return 1;
    const uint8_t first = save[0];
    if (first != 0 && first != 255)
        return 0;
    for (uint16_t i = 1; i < EB_SAVE_BYTES; ++i)
        if (save[i] != first)
            return 0;
    return 1;
}
#endif

void __wrap_opening(uint32_t game)
{
    if (game > EB_GAME_EBGSB)
        return;
    __real_opening(game);
    volatile uint8_t *cart = (volatile uint8_t *)0x0e000000;
#ifdef EB_MENU_CART
    const uint8_t *prefix = eb_prefix[game];
    const uint8_t *seed = eb_seed_table[game];
    const uint8_t *growth = eb_growth[game];
    if (!recognized(cart + game * EB_SAVE_BYTES, game)) {
        setup_text();
        for (uint16_t i = 0; i < 32 * 20; ++i)
            map[i] = 0;
        text(2, 7, "UNKNOWN SAVE FORMAT");
        text(2, 9, "NO FILES CHANGED");
        text(2, 13, "B BACK");
        IO(0) = 0x100;
        while (!(IO(0x130) & 2)) {}
        while (IO(0x130) & 2) {}
        IO(0) = 128;
        return;
    }
#else
    volatile uint32_t *arm = (volatile uint32_t *)0x02034020;
    if (*arm != 0x45424d50u)
        return;
    *arm = 0;
    const uint8_t *prefix = (const uint8_t *)0x02034000;
    const uint8_t *seed = (const uint8_t *)0x02034040;
    const uint8_t *growth = seed + 80;
#endif
    eb_slot_image_t *scratch = (eb_slot_image_t *)0x02030000;
    eb_file_menu_t menu;
    if (eb_save_startup(cart, game, prefix, scratch) == EB_REPAIR_ERROR ||
        eb_menu_open(&menu, cart, game, prefix) != EB_MENU_STAY)
        return;
    setup_text();
    menu.held = ~IO(0x130) & 1023;
    draw(&menu, EB_MENU_STAY);
    IO(0) = 0x100;
    for (;;) {
        while (IO(6) >= 160) {}
        while (IO(6) < 160) {}
        uint16_t keys = ~IO(0x130) & 1023;
        uint16_t pressed = keys & ~menu.held;
        if ((pressed & 2) && menu.screen == EB_FILES)
            break;
        uint8_t review = menu.screen == EB_REVIEW;
        uint32_t result = eb_menu_keys(&menu, keys);
        if (review && menu.screen == EB_REVIEW && (pressed & 1)) {
            eb_game_seed(&menu.seed, seed);
            /* Cold-reset words at $C0:8121/8127. Pre-menu RNG consumers
             * aren't ported yet; keep the preview reproducible. */
            menu.party.random = 0x1234;
            menu.party.auxiliary = 0x5678;
            if (eb_party_init(&menu.party, &menu.seed, growth, game))
                menu.screen = EB_INITIALIZED;
            else
                result = EB_MENU_ERROR;
        }
        if (result == EB_MENU_NEW || result == EB_MENU_SETUP)
            result = eb_menu_begin_setup(&menu, scratch);
        if (pressed)
            draw(&menu, result);
    }
    IO(0) = 128;
}
