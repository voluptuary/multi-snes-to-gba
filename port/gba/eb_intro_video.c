/* Beginnings' two additive 256x256 layers and a rolling text plane. */
#include "../eb_intro.h"
#include "eb_intro_art.h"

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

void eb_intro_video(eb_intro_t *intro)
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
            copy16(0x06004000+(next & 7)*2048, intro_lines+next*1024, 1024);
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
    IO(0) = 128;
    IO(0x50) = IO(0x52) = 0;
    for (uint16_t i = 8; i <= 0x1a; i += 2)
        IO(i) = 0;
}
