/* Host-only mGBA overlay. No cartridge output. The harness supplies
 * synthetic save data and an explicit arm token after launcher handoff. */
#include "../eb_file_menu.h"
#include "eb_probe_font.h"

#define IO(offset) (*(volatile uint16_t *)(0x04000000u + (offset)))
static volatile uint16_t *const map = (volatile uint16_t *)0x06008000;

extern void __real_opening(uint32_t game);

static void text(uint16_t x, uint16_t y, const char *s)
{
    while (*s)
        map[y * 32 + x++] = (uint16_t)(*s++ - ' ');
}

static void draw(const eb_file_menu_t *m, uint32_t result)
{
    for (uint16_t i = 0; i < 32 * 20; ++i)
        map[i] = 0;
    text(2, 1, m->game ? "GIYGAS STRIKES BACK" : "EARTHBOUND BEGINNINGS");
    text(2, 3, "FILE MENU - TEST DATA");
    for (uint16_t i = 0; i < EB_SAVE_SLOTS; ++i) {
        uint16_t y = 6 + i*2;
        const uint8_t list = m->screen == EB_FILES || m->screen == EB_COPY_TO;
        if ((list ? m->cursor-1 : m->selected) == i)
            text(2, y, ">");
        map[y * 32 + 4] = '1' - ' ' + i;
        text(7, y, m->rows[i].occupied ? "SAVED" : "EMPTY");
    }
    if (result != EB_MENU_STAY) {
        text(2, 13, result == EB_MENU_NEW ? "NEW GAME NOT PORTED" :
                    result == EB_MENU_LOAD ? "GAMEPLAY NOT PORTED" :
                    result == EB_MENU_SETUP ? "SETUP NOT PORTED" : "FILE ERROR");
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

void __wrap_opening(uint32_t game)
{
    __real_opening(game);
    volatile uint32_t *arm = (volatile uint32_t *)0x02034020;
    if (*arm != 0x45424d50u || game > EB_GAME_EBGSB)
        return;
    *arm = 0;
    volatile uint8_t *cart = (volatile uint8_t *)0x0e000000;
    const uint8_t *prefix = (const uint8_t *)0x02034000;
    eb_slot_image_t *scratch = (eb_slot_image_t *)0x02030000;
    eb_file_menu_t menu;
    if (eb_save_startup(cart, game, prefix, scratch) == EB_REPAIR_ERROR ||
        eb_menu_open(&menu, cart, game, prefix) != EB_MENU_STAY)
        return;
    /* Opening returns forced blank. Replace its 8bpp BG with 4bpp text. */
    volatile uint16_t *tiles = (volatile uint16_t *)0x06000000;
    for (uint16_t i = 0; i < sizeof(eb_font)/sizeof(eb_font[0]); ++i)
        tiles[i] = eb_font[i];
    volatile uint16_t *palette = (volatile uint16_t *)0x05000000;
    palette[0] = 0x2882;
    palette[1] = 0x7fff;
    IO(8) = 0x1000;
    IO(0x10) = IO(0x12) = 0;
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
        uint32_t result = eb_menu_keys(&menu, keys);
        if (pressed)
            draw(&menu, result);
    }
    IO(0) = 128;
}
