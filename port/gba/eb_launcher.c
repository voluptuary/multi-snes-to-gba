/* Standalone GBA startup. Only the selector's artwork and presentation
 * come from Mother 1+2; neither Japanese game nor its program is linked. */
#include "eb_video.h"
#include "eb_launcher.h"

#define LOAD(address, data) copy16(address, data, sizeof(data)/2)

const char save_type[] __attribute__((section(".save_type"),used)) = "SRAM_V113";
extern void eb_open_game(uint32_t game);

static void splash(uint16_t mode)
{
    /* All three cards advance automatically. Do not consume a key or
     * let a button held through startup confirm the first cartridge. */
    IO(0x50) = 0xff;
    for (uint16_t i = 0; i < 144; ++i) {
        eb_vblank();
        IO(0x54) = i < 16 ? 16-i : i >= 128 ? i-127 : 0;
        IO(0) = mode;
    }
    eb_vblank();
    IO(0) = 128;
    IO(0x50) = IO(0x54) = 0;
}

static void startup(void)
{
    IO(0) = 128;
    IO(8) = 0x000b;
    LOAD(0x06008000, mark_tiles);
    LOAD(0x06000000, mark_map);
    LOAD(0x05000000, mark_pal);
    splash(0x100);
    IO(0x20) = IO(0x26) = 256;
    LOAD(0x06000000, credits);
    splash(0x403);
    LOAD(0x06008000, start_tiles);
    LOAD(0x06000000, start_map);
    LOAD(0x05000000, start_pal);
    splash(0x100);
}

static void position(uint16_t game, int16_t x, int16_t y)
{
    /* Original cartridge blocks start at column five. */
    IO(0x14+4*game) = 40-x;
    IO(0x16+4*game) = -y;
}

static void priority(uint16_t game)
{
    volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
    IO(10) = 0x109+game;
    IO(12) = 0x20a-game;
    for (uint16_t i = 16; i < 48; ++i) {
        uint16_t c = selector_pal[i];
        pal[i] = (i-16)/16 == game ? c : (c & 0x7bde) >> 1;
    }
}

static void swap(uint16_t game)
{
    /* The two layers separate, exchange priorities, then converge. */
    static const int16_t x[] = {40,44,48,51,55,58,62,65,69,72};
    static const int16_t back[] = {88,85,81,78,74,71,67,64,60,56};
    eb_vblank();
    eb_vblank();
    for (int16_t i = 1; i <= 5; ++i) {
        eb_vblank();
        position(game, 56-3*i, 32-6*i);
        position(game^1, 72+3*i, 72+6*i);
    }
    for (int16_t i = 0; i < 10; ++i) {
        eb_vblank();
        if (!i) priority(game);
        position(game, x[i], 8*i);
        position(game^1, back[i], 104-8*i);
    }
}

/* Retain the selector's two preference records, outside both games. */
static uint16_t preference(uint16_t write, uint16_t game)
{
    static const uint8_t tag[12] = {'M','O','T','S','E','L','1','2','8',2,0,0};
    volatile uint8_t *save = (volatile uint8_t *)0x0e007f00;
    for (uint16_t n = 0; n < 2; ++n, save += 16) {
        if (write) {
            for (uint16_t i = 0; i < 12; ++i) save[i] = tag[i];
            save[12] = game;
            save[13] = save[14] = save[15] = 0;
        } else {
            uint16_t i = 0;
            while (i < 12 && save[i] == tag[i]) ++i;
            if (i == 12 && save[12] <= 1 && !save[13] && !save[14] && !save[15])
                return save[12];
        }
    }
    return game;
}

static uint16_t select_game(uint16_t game)
{
    IO(0) = 128;
    IO(8) = 0xb;
    IO(0x10) = IO(0x12) = IO(0x50) = IO(0x54) = 0;
    LOAD(0x06008000, selector_tiles);
    LOAD(0x06000000, selector_maps);
    LOAD(0x05000000, selector_pal);
    position(game, 72, 72);
    position(game^1, 56, 32);
    priority(game);
    uint16_t held = ~IO(0x130);
    for (;;) {
        eb_vblank();
        IO(0) = 0x0700;
        uint16_t keys = ~IO(0x130);
        uint16_t pressed = keys & ~held;
        held = keys;
        if (pressed & 9) break;
        if ((pressed & 0xc0) && (keys & 0xc0) != 0xc0) {
            game ^= 1;
            swap(game);
            held = ~IO(0x130);
        }
    }
    IO(0) = 128;
    return preference(1, game);
}

int main(void)
{
    startup();
    uint16_t game = preference(0, 0);
    for (;;) {
        game = select_game(game);
        eb_open_game(game);
    }
}
