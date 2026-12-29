/* Native file menu shared by the development cartridge and mGBA harness. */
#include "../eb_file_menu.h"
#include "eb_menu_art.h"
#ifdef EB_MENU_CART
#include "eb_menu_prefix.h"
#endif

#define IO(offset) (*(volatile uint16_t *)(0x04000000u + (offset)))
/* Mode 4's VRAM is halfword-only. Compose byte pixels in separate EWRAM
 * below the save scratch, DMA to the hidden page, flip during VBlank. */
static uint8_t *const pixels = (uint8_t *)0x02020000;
typedef struct {
    const uint8_t *style, *border;
    uint8_t game;
} view_t;

extern void __real_opening(uint32_t game);
extern void eb_intro_video(eb_intro_t *intro, const uint8_t *name);

static void setup_video(uint32_t game)
{
    volatile uint16_t *palette = (volatile uint16_t *)0x05000000;
    for (uint16_t i = 0; i < 256; ++i)
        palette[i] = eb_palette[game][i];
    IO(0x0c) = 0;
    IO(0x20) = IO(0x26) = 256;
    IO(0x22) = IO(0x24) = 0;
    IO(0x28) = IO(0x2a) = IO(0x2c) = IO(0x2e) = 0;
}

static void publish(void)
{
    volatile uint32_t *dma = (volatile uint32_t *)0x040000d4;
    uint16_t page = (IO(0) ^ 16) & 16;
    dma[0] = (uint32_t)pixels;
    dma[1] = page ? 0x0600a000 : 0x06000000;
    __asm__ volatile("" ::: "memory");
    dma[2] = 0x84000000 | (240*160/4);
    __asm__ volatile("nop\nnop" ::: "memory");
    while (IO(6) >= 160) {}
    while (IO(6) < 160) {}
    IO(0) = 0x404 | page;
}

static view_t background(uint8_t game, uint8_t flavor)
{
    uint8_t n = flavor && flavor <= 5 ? flavor-1 : 0;
    view_t v = {eb_styles[game]+n*5, eb_borders[game]+n*289, game};
    uint32_t *dst = (uint32_t *)pixels;
    uint32_t a = v.style[0]*0x01010101u, b = v.style[1]*0x01010101u;
    for (uint16_t y = 0; y < 160; ++y) {
        for (uint16_t x = 0; x < 15; ++x) {
            *dst++ = a; *dst++ = a; *dst++ = b; *dst++ = b;
        }
        if ((y & 7) == 7) {
            uint32_t tmp = a; a = b; b = tmp;
        }
    }
    return v;
}

static void fill(uint16_t x, uint16_t y, uint16_t w, uint16_t h, uint8_t color)
{
    for (uint16_t j = 0; j < h; ++j) {
        uint8_t *dst = pixels + (y+j)*240+x;
        for (uint16_t i = 0; i < w; ++i)
            dst[i] = color;
    }
}

static void window(const view_t *v, uint16_t x, uint16_t y, uint16_t w, uint16_t h)
{
    /* Stretch only flat spans; retain each patch's eight-pixel corners. */
    volatile uint32_t *dma = (volatile uint32_t *)0x040000d4;
    for (uint16_t j = 0; j < h; ++j) {
        const uint8_t *row = v->border + 17*(j < 8 ? j : j >= h-8 ? 17+j-h : 8);
        uint8_t *dst = pixels + (y+j)*240+x;
        for (uint16_t i = 0; i < 8; ++i) {
            if (row[i]) dst[i] = row[i];
            if (row[i+9]) dst[w-8+i] = row[i+9];
        }
        if (x & 1) {
            for (uint16_t i = 8; i < w-8; ++i)
                dst[i] = row[8];
        } else {
            uint32_t span = row[8]*0x01010101u;
            dma[0] = (uint32_t)&span;
            dma[1] = (uint32_t)(dst+8);
            __asm__ volatile("" ::: "memory");
            dma[2] = 0x81000000 | ((w-16)/2);
            __asm__ volatile("nop\nnop" ::: "memory");
        }
    }
}

static uint16_t glyph(const view_t *v, uint16_t x, uint16_t y, uint8_t c)
{
    if (c < 32 || c > 127)
        c = '?';
    if (x <= 232 && y <= 144) {
        const uint16_t *off = eb_font_offsets[v->game];
        uint8_t *dst = pixels + y*240 + x;
        uint8_t color = v->style[4];
        for (uint16_t i = off[c-32]; i < off[c-31]; ++i)
            dst[eb_font_pts[i]] = color;
    }
    return x + eb_widths[v->game][c-32]+1;
}

static void text(const view_t *v, uint16_t x, uint16_t y, const char *s)
{
    while (*s)
        x = glyph(v, x, y, *s++);
}

static uint16_t name(const view_t *v, uint16_t x, uint16_t y,
                     const uint8_t *s, uint8_t size)
{
    for (uint16_t i = 0; i < size && s[i]; ++i)
        x = glyph(v, x, y, s[i]-0x30);
    return x;
}

static void number(const view_t *v, uint16_t right, uint16_t y, uint32_t value)
{
    do {
        right -= 6;
        glyph(v, right, y, '0'+value%10);
        value /= 10;
    } while (value && right >= 6);
}

static void arrow(const view_t *v, uint16_t x, uint16_t y)
{
    for (uint16_t i = 0; i < 4; ++i)
        fill(x+i, y+3+i, 1, 8-i*2, v->style[4]);
}

static void portrait(const view_t *v, uint16_t x, uint16_t y, uint8_t field)
{
    const uint8_t *src = eb_sprites[v->game] + field*768;
    for (uint16_t j = 0; j < 24; ++j)
        for (uint16_t i = 0; i < 32; ++i, ++src)
            if (*src)
                pixels[(y+j)*240+x+i] = *src;
}

static uint16_t key_x(uint8_t row, uint8_t col)
{
    static const uint8_t commands[] = {16, 152, 216};
    if (row == EB_COMMANDS) return commands[col];
    if (row == 4 && col < 2) return col ? 72 : 16;
    if (col >= eb_key_counts[row]-2)
        return col == eb_key_counts[row]-1 ? 208 : 192;
    return 16 + col*16;
}

static uint16_t key_y(uint8_t row)
{
    return row == EB_COMMANDS ? 135 : 49+14*row;
}

/* A direction-only input needs two 4x8 patches, not a page rebuild.
 * All cursor x positions are even and the gaps contain only window fill.
 * Keep the EWRAM copy coherent with the displayed Mode 4 page. */
static void key_cursor(const view_t *v, uint8_t row, uint8_t col, uint8_t visible)
{
    uint16_t x = key_x(row, col)-6, y = key_y(row);
    if (visible) arrow(v, x, y);
    else fill(x, y+3, 4, 8, v->style[2]);
    volatile uint16_t *page = (volatile uint16_t *)((IO(0)&16) ? 0x0600a000u : 0x06000000u);
    for (uint16_t j = 3; j < 11; ++j) {
        uint16_t p = (y+j)*240+x;
        page[p/2] = pixels[p] | (pixels[p+1] << 8);
        page[p/2+1] = pixels[p+2] | (pixels[p+3] << 8);
    }
}

static void editor(const view_t *v, const eb_file_menu_t *m)
{
    static const char *const prompts[] = {"Please name him.", "Name her, too.",
        "Name your friend.", "Name another friend.", "Name your pet.",
        "Favorite homemade food?", "What's your favorite thing?"};
    portrait(v, 0, 6, m->field);
    uint16_t width = m->game ? 64 : 88;
    window(v, 32, 5, width, 32);
    window(v, 32+width, 5, 208-width, 32);
    text(v, 40+width, 13, !m->game && m->field == 3 ? "Name your other friend." : prompts[m->field]);
    uint16_t end = name(v, 40, 13, m->names[m->field], 10);
    uint8_t limit = !m->game && m->field == 5 ? 10 : 6;
    for (uint8_t i = 0; i < limit; ++i)
        if (!m->names[m->field][i]) {
            fill(end+1, 19, 2, 2, v->style[4]);
            end += 4;
        }
    /* Same row/column groups as the patch, with 14px vertical pitch. */
    window(v, 0, 41, 240, 116);
    for (uint8_t row = 0; row < EB_KEY_ROWS; ++row) {
        uint16_t y = key_y(row);
        for (uint8_t col = 0; col < eb_key_counts[row]; ++col) {
            uint16_t x = key_x(row, col);
            if (row == EB_COMMANDS) {
                static const char *const choices[] = {"Don't Care", "Backspace", "OK"};
                text(v, x, y, choices[col]);
            } else if (row == 4 && col < 2) {
                text(v, x, y, col ? "small" : "CAPITAL");
            } else {
                glyph(v, x, y, eb_name_key(row, col, m->lower));
            }
            if (m->column == col && m->line == row)
                arrow(v, x-6, y);
        }
    }
}

static void review(const view_t *v, const eb_file_menu_t *m)
{
    for (uint8_t i = 0; i < 4; ++i) {
        uint16_t y = 5+29*i;
        portrait(v, 9, y+2, i);
        window(v, 41, y, 58, 29);
        name(v, 49, y+7, m->names[i], 6);
    }
    if (m->game) {
        portrait(v, 104, 7, 4);
        window(v, 144, 5, 76, 29);
        name(v, 154, 12, m->names[4], 6);
        window(v, 106, 78, 114, 43);
        text(v, 114, 84, "Coolest thing:");
        name(v, 166, 100, m->names[6], 6);
    }
    uint16_t food = m->game ? 34 : 5;
    window(v, 106, food, 114, 44);
    text(v, 114, food+6, "Favorite food:");
    name(v, 148, food+22, m->names[5], 10);
    window(v, 24, 126, 192, 32);
    text(v, 32, 134, "Are you sure?");
    text(v, 152, 134, "Yep");
    text(v, 184, 134, "Nope");
    arrow(v, m->column ? 178 : 146, 134);
}

static void preview(const view_t *v, const eb_file_menu_t *m)
{
    window(v, 12, 8, 216, 108);
    text(v, 24, 16, "Party");
    text(v, 93, 16, "Level");
    text(v, 130, 16, "HP");
    text(v, 158, 16, "PP");
    text(v, 194, 16, "EXP");
    for (uint16_t i = 0; i < 4; ++i) {
        const eb_member_t *p = &m->party.members[i];
        uint16_t y = 36+i*19;
        name(v, 24, y, m->names[i], 6);
        number(v, 112, y, p->level);
        number(v, 142, y, p->hp);
        number(v, 170, y, p->pp);
        number(v, 212, y, p->experience);
    }
    window(v, 12, 120, 216, 32);
    text(v, 21, 128, "Gameplay not ported. B: Review");
}

static void files(const view_t *v, const eb_file_menu_t *m)
{
    static const char *const speeds[] = {"Fast", "Medium", "Slow"};
    static const char *const sounds[] = {"Stereo", "Mono"};
    static const char *const flavors[2][5] = {
        {"Plain flavor", "Spearmint flavor", "Tuna flavor", "Mayo flavor", "Grape flavor"},
        {"Plain flavor", "Mint flavor", "Strawberry flavor", "Banana flavor", "Peanut flavor"}
    };
    window(v, 0, 4, 240, 60);
    for (uint8_t i = 0; i < 3; ++i) {
        uint16_t y = 11+15*i;
        if (m->screen == EB_FILES && m->cursor == i+1)
            arrow(v, 10, y);
        if (m->screen != EB_FILES && m->selected == i)
            fill(16, y, m->rows[i].occupied ? 216 : 88, 15, v->style[3]);
        glyph(v, 16, y, '1'+i);
        glyph(v, 22, y, ':');
        if (!m->rows[i].occupied)
            text(v, 28, y, "Start New Game");
        else {
            const volatile uint8_t *record = eb_save_record(m->cart, m->game, 2*i);
            name(v, 28, y, m->rows[i].name, 6);
            text(v, 80, y, "Level:");
            number(v, 122, y, record[0x1fe]);
            text(v, 136, y, "Text Speed:");
            uint8_t speed = record[EB_SPEED_OFFSET];
            text(v, 191, y, speeds[speed && speed <= 3 ? speed-1 : 1]);
        }
    }
    if (m->screen == EB_FILES)
        return;
    if (m->screen < EB_SPEED) {
        static const char *const actions[] = {"Continue", "Copy", "Delete", "Set Up"};
        static const uint8_t positions[] = {48, 96, 128, 168};
        window(v, 32, 57, 176, 31);
        for (uint8_t i = 0; i < 4; ++i) {
            if (i == 1 && !m->empty_mask)
                continue;
            uint16_t x = positions[i];
            if (m->screen == EB_ACTIONS && m->cursor == i+1)
                arrow(v, x-6, 65);
            if ((m->screen == EB_COPY_TO && i == 1) || (m->screen == EB_CONFIRM_ERASE && i == 2))
                fill(x, 65, 32, 15, v->style[3]);
            text(v, x, 65, actions[i]);
        }
        if (m->screen == EB_COPY_TO) {
            window(v, 72, 91, 96, 64);
            text(v, 80, 99, "Copy to where?");
            uint16_t y = 115;
            for (uint8_t i = 0; i < 3; ++i) {
                if (!(m->empty_mask & (1u << i))) continue;
                if (m->cursor == i+1) arrow(v, 82, y);
                glyph(v, 88, y, '1'+i);
                glyph(v, 94, y, ':');
                y += 16;
            }
        } else if (m->screen == EB_CONFIRM_ERASE) {
            window(v, 36, 85, 168, 73);
            text(v, 44, 92, "Are you sure you want to delete?");
            glyph(v, 44, 106, '1'+m->selected);
            glyph(v, 50, 106, ':');
            name(v, 60, 106, m->rows[m->selected].name, 6);
            text(v, 52, 120, "No");
            text(v, 52, 134, "Yes");
            arrow(v, 46, m->cursor ? 134 : 120);
        }
        return;
    }
    /* Compress the SNES gaps and stagger the panels to fit 160 lines. */
    window(v, 8, 77, 128, 78);
    text(v, 16, 84, "Please select text speed.");
    for (uint8_t i = 0; i < 3; ++i) {
        uint16_t y = 99+15*i;
        if (m->screen == EB_SPEED && m->cursor == i+1) arrow(v, 18, y);
        if (m->screen > EB_SPEED && m->settings[0] == i+1) fill(24, y, 40, 15, v->style[3]);
        text(v, 24, y, speeds[i]);
    }
    if (m->screen == EB_SPEED) return;
    window(v, 58, 89, 144, 64);
    text(v, 66, 97, "Please select sound setting.");
    for (uint8_t i = 0; i < 2; ++i) {
        uint16_t y = 113+16*i;
        if (m->screen == EB_SOUND && m->cursor == i+1) arrow(v, 68, y);
        if (m->screen == EB_WINDOW && m->settings[1] == i+1) fill(74, y, 36, 15, v->style[3]);
        text(v, 74, y, sounds[i]);
    }
    if (m->screen == EB_SOUND) return;
    window(v, 112, 40, 120, 118);
    text(v, 120, 48, "Which style of windows");
    text(v, 120, 62, "do you prefer?");
    for (uint8_t i = 0; i < 5; ++i) {
        uint16_t y = 77+14*i;
        if (m->cursor == i+1) arrow(v, 122, y);
        text(v, 128, y, flavors[m->game][i]);
    }
}

static void draw(const eb_file_menu_t *m, uint32_t result)
{
    uint8_t flavor = m->screen == EB_WINDOW ? m->cursor :
                     m->screen >= EB_SPEED ? m->settings[2] :
                     m->rows[m->screen == EB_FILES ? m->cursor-1 : m->selected].row_parameter >> 8;
    view_t v = background(m->game, flavor);
    if (m->screen == EB_NAMING) editor(&v, m);
    else if (m->screen == EB_REVIEW) review(&v, m);
    else if (m->screen == EB_INITIALIZED) preview(&v, m);
    else files(&v, m);
    if (result != EB_MENU_STAY) {
        window(&v, 44, 108, 152, 32);
        text(&v, 52, 116, result == EB_MENU_LOAD ? "Gameplay not ported" : "File error");
    }
    publish();
}

#ifdef EB_MENU_CART
/* Never erase an unknown nonblank partition in this development build. */
static uint32_t recognized(const volatile uint8_t *save, uint32_t game)
{
    if (save[EB_SAVE_BYTES-2] == eb_marker[game][0] &&
        save[EB_SAVE_BYTES-1] == eb_marker[game][1])
        return 1;
    const uint8_t first = save[0];
    if (first != 0 && first != 255) return 0;
    for (uint16_t i = 1; i < EB_SAVE_BYTES; ++i)
        if (save[i] != first) return 0;
    return 1;
}
#endif

static void title_screen(uint32_t game)
{
    /* Opening returns in forced blank. BG0 block 24 follows the shared
     * 8bpp tiles; only the rotating globe's cells change during VBlank. */
    volatile uint16_t *tiles = (volatile uint16_t *)0x06000000;
    volatile uint16_t *map = (volatile uint16_t *)0x0600c000;
    volatile uint16_t *palette = (volatile uint16_t *)0x05000000;
    const uint16_t *gfx = game ? gsb_title_tiles : eb_title_tiles;
    const uint16_t *cells = game ? gsb_title_map : eb_title_map;
    const uint16_t *colors = game ? gsb_title_colors : eb_title_colors;
    uint16_t size = game ? sizeof(gsb_title_tiles)/2 : sizeof(eb_title_tiles)/2;
    uint16_t inks = game ? sizeof(gsb_title_colors)/2 : sizeof(eb_title_colors)/2;
    for (uint16_t i = 0; i < size; ++i) tiles[i] = gfx[i];
    for (uint16_t i = 0; i < 640; ++i) map[i] = cells[i];
    for (uint16_t i = 0; i < inks; ++i) palette[i] = colors[i];
    IO(8) = 0x1880;
    IO(0x10) = IO(0x12) = 0;
    uint16_t held = ~IO(0x130) & 9;
    uint16_t phase = 0, ticks = 0;
    const uint16_t count = sizeof(eb_title_cells)/2;
    for (;;) {
        while (IO(6) >= 160) {}
        while (IO(6) < 160) {}
        IO(0) = 0x100;
        uint16_t keys = ~IO(0x130) & 9;
        if (keys & ~held) break;
        held = keys;
        if (game == EB_GAME_EBGSB) continue;
        if (ticks == 10) {
            ticks = 0;
            if (++phase == 6) phase = 0;
            for (uint16_t i = 0; i < count; ++i)
                map[eb_title_cells[i]] = eb_title_globe[phase*count+i];
        }
        ++ticks;
    }
    IO(0) = 128;
}

void __wrap_opening(uint32_t game)
{
    if (game > EB_GAME_EBGSB) return;
    __real_opening(game);
    title_screen(game);
    volatile uint8_t *cart = (volatile uint8_t *)0x0e000000;
#ifdef EB_MENU_CART
    const uint8_t *prefix = eb_prefix[game];
    const uint8_t *seed = eb_seed_table[game];
    const uint8_t *growth = eb_growth[game];
    if (!recognized(cart + game * EB_SAVE_BYTES, game)) {
        setup_video(game);
        view_t v = background(game, 1);
        window(&v, 24, 43, 192, 74);
        text(&v, 36, 52, "Unknown save format");
        text(&v, 36, 68, "No files changed");
        text(&v, 36, 92, "B: Back");
        publish();
        while (!(IO(0x130) & 2)) {}
        while (IO(0x130) & 2) {}
        IO(0) = 128;
        return;
    }
#else
    volatile uint32_t *arm = (volatile uint32_t *)0x02034020;
    if (*arm != 0x45424d50u) return;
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
    eb_menu_name_data(&menu, eb_names[game], eb_widths[game]);
    setup_video(game);
    menu.held = ~IO(0x130) & 1023;
    draw(&menu, EB_MENU_STAY);
    for (;;) {
        while (IO(6) >= 160) {}
        while (IO(6) < 160) {}
        uint16_t keys = ~IO(0x130) & 1023;
        uint16_t pressed = keys & ~menu.held;
        if ((pressed & 2) && menu.screen == EB_FILES) break;
        if (menu.screen == EB_NAMING && pressed && !(pressed & ~0xf0u)) {
            uint8_t row = menu.line, col = menu.column;
            eb_menu_keys(&menu, keys);
            uint8_t style = menu.settings[2]-1;
            view_t v = {eb_styles[game]+style*5, eb_borders[game]+style*289, game};
            key_cursor(&v, row, col, 0);
            key_cursor(&v, menu.line, menu.column, 1);
            continue;
        }
        uint8_t review_page = menu.screen == EB_REVIEW;
        uint32_t result = eb_menu_keys(&menu, keys);
        if (review_page && menu.screen == EB_REVIEW && (pressed & 1)) {
            if (!eb_menu_confirm(&menu, seed, growth))
                result = EB_MENU_ERROR;
            else {
                eb_intro_video(&menu.intro, menu.names[0]);
                menu.held = ~IO(0x130) & 1023;
                setup_video(game);
            }
        }
        if (result == EB_MENU_NEW || result == EB_MENU_SETUP)
            result = eb_menu_begin_setup(&menu, scratch);
        if (pressed) draw(&menu, result);
    }
    IO(0) = 128;
}
