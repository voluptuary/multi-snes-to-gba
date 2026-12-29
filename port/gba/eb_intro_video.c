/* Beginnings' two additive 256x256 layers and a rolling text plane. */
#include "../eb_intro.h"
#include "eb_intro_art.h"
#include "eb_onett.h"

#define IO(n) (*(volatile uint16_t *)(0x04000000u+(n)))

static void copy16(uint32_t address, const uint16_t *src, uint32_t count)
{
    volatile uint32_t *dma = (volatile uint32_t *)0x040000d4;
    dma[0] = (uint32_t)src;
    dma[1] = address;
    dma[2] = 0x80000000u | count;
    __asm__ volatile("nop\nnop" ::: "memory");
}

static void load_layers(void)
{
    IO(0) = 128;
    copy16(0x06000000, intro_stars, sizeof(intro_stars)/2);
    copy16(0x06001000, intro_clouds, sizeof(intro_clouds)/2);
    copy16(0x0600e800, intro_maps, 2048);
    /* Eight slots of 64 tiles, plus tile 512 for the gaps. Each slot
     * covers two tile rows in a four-row band. Never overwrite a live row. */
    volatile uint16_t *tiles = (volatile uint16_t *)0x06004000;
    volatile uint16_t *map = (volatile uint16_t *)0x0600e000;
    for (uint16_t i = 0; i < 513*16; ++i)
        tiles[i] = 0;
    for (uint16_t i = 0; i < 1024; ++i) {
        uint16_t y = i & 127;
        map[i] = 0x2000 | (y >= 32 && y < 96 ? (i/128)*64+y-32 : 512);
    }
    IO(8) = (28 << 8) | 4;
    IO(10) = (29 << 8) | 1;
    IO(12) = (30 << 8) | 2;
    IO(0x50) = 0x0442;  /* BG1 + BG2; opaque BG0 letters */
    IO(0x52) = 0x1010;
    IO(0x10) = 8;
}

static void brightness(uint16_t level)
{
    /* BLDCNT is already doing additive composition. Fade the two
     * palettes instead of switching to hardware brightness mode. */
    volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
    for (uint16_t i = 0; i < sizeof(intro_colors)/2; ++i) {
        uint32_t c = intro_colors[i];
        pal[i] = ((((c & 0x7c1f)*level) >> 4) & 0x7c1f) |
                 ((((c & 0x03e0)*level) >> 4) & 0x03e0);
    }
}

static void beginnings(eb_intro_t *intro)
{
    if (intro->phase != EB_INTRO_SCENE_LOAD || intro->bg_a != 0x122 || intro->bg_b != 0x121)
        return;
    load_layers();
    eb_intro_loaded(intro);
    uint16_t line = 0, next = 0;
    for (uint16_t frame = intro_starts[0]; frame <= intro_starts[30]+16; ++frame) {
        while (IO(6) >= 160) {}
        while (IO(6) < 160) {}
        if (!(IO(0x130) & 2)) break; /* Development exit to party preview. */
        if (frame <= intro_starts[0]+16)
            brightness(frame-intro_starts[0]);
        if (frame >= intro_starts[30])
            brightness(intro_starts[30]+16-frame);
        if (line < 30 && frame == intro_starts[line+1]) {
            ++line;
            if (line < 30) {
                /* $C4:9DD6: the build resolved the static text before
                 * each 09. Keep the cursor after that command. */
                intro->scene_text = 0xf80000u | intro_offsets[line];
                intro->phase = EB_INTRO_SCROLL;
            }
        }
        if (line < 30 && intro->phase == EB_INTRO_SCROLL) {
            eb_intro_scroll(intro);
            if (frame == intro_double[line])
                eb_intro_scroll(intro);
        }
        uint16_t y = intro->scroll_y;
        if (next < 30 && y == 64+32*next) {
            copy16(0x06004000+(next & 7)*2048, intro_lines+intro_line_offsets[next], 1024);
            ++next;
        }
        /* Center the 240x160 viewport at (8,32). The star layer moves
         * vertically at half the speed of the nebula. Both wrap at 256. */
        IO(0x12) = 32+y;
        IO(0x14) = IO(0x18) = 8+y;
        IO(0x16) = 33-y/2;
        IO(0x1a) = 33-y;
        IO(0) = 0x0700;
    }
}

/* Onett flyover only. Select the next 64-tile row in the 512x256
 * hardware ring; each half occupies a different screen block. */
static void map_row(uint16_t shot, uint16_t row)
{
    const uint16_t *src = onett_map+onett_base[shot]+64*(row-onett_top[shot]);
    uint32_t dst = 0x0600c000u + (row & 31)*64;
    copy16(dst, src, 32);
    copy16(dst+2048, src+32, 32);
}

static uint16_t caption_char(uint8_t *dst, uint16_t x, uint8_t code)
{
    /* $C4:999B: patch character minus $50, width plus one, inverted
     * 8x16 halves. Clip to the narrower GBA viewport. */
    if (code < 0x50 || code >= 0xb0)
        return x;
    uint16_t id = code-0x50;
    const uint8_t *font = onett_font+32*id;
    uint16_t width = onett_width[id]+1;
    for (uint16_t u = 0; u < width && x+u < 240; ++u)
        for (uint16_t v = 0; v < 16; ++v)
            if (!(font[(u/8)*16+v] & (128 >> (u & 7))))
                dst[240*v+x+u] = 1;
    return x+width;
}

static void caption(uint16_t shot, const uint8_t *name)
{
    /* Reuse the Mode 4 menu scratch while the map is offscreen. */
    uint8_t *dst = (uint8_t *)0x02020000;
    for (uint16_t i = 0; i < 240*16; ++i)
        dst[i] = 0;
    const uint8_t *s = onett_captions+36*shot;
    uint16_t x = 32-8+*s++;
    while (*s) {
        if (*s == 8 && s[1] == 1) {
            for (uint16_t i = 0; i < 6 && name[i]; ++i)
                x = caption_char(dst, x, name[i]);
            s += 2;
        } else {
            x = caption_char(dst, x, *s++);
        }
    }
    /* Game Pak DMA advances a ROM source even in fixed-address mode.
     * Keep the fill word in writable stack RAM instead. */
    volatile uint32_t zero = 0;
    volatile uint32_t *dma = (volatile uint32_t *)0x040000d4;
    dma[0] = (uint32_t)&zero;
    dma[1] = 0x06000000;
    dma[2] = 0x81000000 | (240*160/2);
    __asm__ volatile("nop\nnop" ::: "memory");
    copy16(0x06000000+240*(103-32), (const uint16_t *)dst, 240*16/2);
}

static uint32_t wait_frame(void)
{
    while (IO(6) >= 160) {}
    while (IO(6) < 160) {}
    return IO(0x130) & 2;
}

static void onett_brightness(uint16_t level)
{
    volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
    const uint16_t count = sizeof(onett_colors) / sizeof(onett_colors[0]);
    /* Thumb has no divide instruction. For n <= 31*15, multiplying by
     * ceil(65536/15) adds less than 1/15 before truncation, so this
     * gives exactly floor(n/15) for every channel and fade level. */
    const uint32_t scale = level * 4370u;
    for (uint16_t i = 0; i < count; ++i) {
        uint32_t c = onett_colors[i];
        uint32_t r = ((c & 31u) * scale) >> 16;
        uint32_t g = (((c >> 5) & 31u) * scale) >> 16;
        uint32_t b = (((c >> 10) & 31u) * scale) >> 16;
        pal[i] = (uint16_t)(r | (g << 5) | (b << 10));
    }
    for (uint16_t i = count; i < 256u; ++i)
        pal[i] = 0;
}

static void onett(eb_intro_t *intro, const uint8_t *name)
{
    /* $C5:E70B new-world route, frames relative to $C1:FF2A.
     * The three shots are specialized to this event; there is no world
     * simulation or player movement while the camera owns the viewport. */
    static const uint16_t start[] = {148, 959, 1786};
    static const uint16_t fade[] = {455, 1284, 2486};
    static const uint16_t title[] = {582, 1413, 2613};
    static const uint16_t from_x[] = {1955, 1873, 2536};
    static const uint16_t from_y[] = {1655, 1311, 774};
    static const uint16_t move[] = {149, 978, 1806};
    uint16_t frame = start[0];
    IO(0) = 128;
    for (uint16_t shot = 0; shot < 3; ++shot) {
        copy16(0x06000000, onett_tiles, sizeof(onett_tiles)/2);
        while (frame < start[shot]) {
            if (!wait_frame()) return;
            ++frame;
        }
        if (!shot && !eb_intro_loaded(intro)) return;
        IO(8) = 0x5880; /* 8bpp, screen blocks 24/25, 64x32 tiles */
        uint16_t row = 0xffff;
        uint16_t previous_level = 0;
        uint32_t distance = shot == 2 ? 32257 : 59913;
        for (; frame < fade[shot]+112; ++frame) {
            /* 16.16 camera displacement. The PPU shows the previous
             * position; the last pan stops over the house after 552 steps. */
            uint16_t t = frame-1;
            if (t > move[shot] && (shot != 2 || t <= 2358))
                distance += shot == 2 ? 65281u : 46341u;
            uint16_t d = distance >> 16;
            uint16_t x = from_x[shot]+(shot == 0 ? -d : shot == 1 ? d : 0);
            uint16_t y = from_y[shot]-d;
            if (shot == 1 && t < move[shot]) { x = 1872; y = 1312; }
            if (shot == 2 && t < move[shot]) y = 776;
            uint16_t first = (y+33)/8;
            if (row == 0xffff) {
                for (uint16_t i = 0; i < 21; ++i)
                    map_row(shot, first+i);
                row = first;
            }
            if (!wait_frame()) return;
            if (row != first) {
                map_row(shot, first);
                row = first;
            }
            uint16_t level = 1+(frame-start[shot])/2;
            if (level > 15) level = 15;
            if (frame >= fade[shot]) level = 14-(frame-fade[shot])/8;
            if (level != previous_level) {
                onett_brightness(level);
                previous_level = level;
            }
            IO(0x10) = x+8;
            IO(0x12) = y+33;
            IO(0) = 0x0100;
        }
        IO(0) = 128;
        onett_brightness(0);
        caption(shot, name);
        while (frame < title[shot]) {
            if (!wait_frame()) return;
            ++frame;
        }
        for (uint16_t i = 0; i < 264; ++i, ++frame) {
            if (!wait_frame()) return;
            uint16_t level = 1+i/3;
            if (level > 15) level = 15;
            if (i >= 222) level = 14-(i-222)/3;
            *(volatile uint16_t *)0x05000000 = 0;
            *(volatile uint16_t *)0x05000002 = (31*level/15)*33 + ((27*level/15) << 10);
            IO(0) = 0x404;
        }
        IO(0) = 128;
    }
}

void eb_intro_video(eb_intro_t *intro, const uint8_t *name)
{
    if (intro->phase == EB_INTRO_SCENE_LOAD)
        beginnings(intro);
    else if (intro->phase == EB_INTRO_WORLD_LOAD)
        onett(intro, name);
    IO(0) = 128;
    IO(0x50) = IO(0x52) = 0;
    for (uint16_t i = 8; i <= 0x1a; i += 2)
        IO(i) = 0;
}
