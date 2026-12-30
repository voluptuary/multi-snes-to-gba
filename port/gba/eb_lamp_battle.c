/* Beginnings: the first encounter through single-enemy targeting. */
#include "../eb_party.h"
#include "eb_video.h"
#include "eb_intro_art.h"

#define UI_MAP 0x0600c000u
#define ENEMY_MAP 0x0600c800u
#define WAVE_MAP 0x0600d000u

/* Write one 8bpp tile pixel without byte writes to VRAM. */
static void ink(uint16_t tile, uint16_t off, uint16_t color)
{
    volatile uint16_t *p = (volatile uint16_t *)0x06000000 + 32*tile + (off >> 1);
    if (off & 1) *p = (*p & 255) | (color << 8);
    else *p = (*p & 0xff00) | color;
}

static void battle_name(const uint8_t *name, uint16_t header)
{
    const uint16_t *font = header ? intro_command_font : intro_status_font;
    const uint16_t *widths = header ? intro_command_widths : intro_status_widths;
    uint16_t height = header ? 8 : 16, x = header ? 0 : 2;
    for (uint16_t i = 0; i < 6 && name[i]; ++i) {
        uint16_t c = name[i]-80;
        if (c >= 96) break;
        for (uint16_t y = 0; y < height; ++y) {
            uint16_t row = font[height*c+y];
            for (uint16_t u = 0; u < 8 && x+u < (header ? 40 : 32); ++u) {
                if (row & (128 >> u)) continue;
                uint16_t tile = (header ? 53 : 45+4*(y >> 3))+((x+u) >> 3);
                ink(tile, (y & 7)*8+((x+u) & 7), header ? 1 : 17);
            }
        }
        x += widths[c];
    }
}

static void counter(uint16_t y, uint16_t value)
{
    volatile uint16_t *map = (volatile uint16_t *)UI_MAP + 32*y;
    for (uint16_t i = 0; i < 3; ++i) {
        uint16_t digit = i && !value ? 10 : value % 10;
        map[17-i] = intro_fight_digits[2*digit];
        map[49-i] = intro_fight_digits[2*digit+1];
        value /= 10;
    }
}

static void battle_load(uint16_t frame, const uint8_t *name, const eb_member_t *leader)
{
    if (frame == 84) {
        copy16(0x06000000, intro_fight_tiles, sizeof(intro_fight_tiles)/2);
        copy16(0x06008000, intro_fight_patterns, sizeof(intro_fight_patterns)/2);
        copy16(WAVE_MAP, intro_fight_bg, 1024);
    } else if (frame == 85) {
        fill16(UI_MAP, 0, 2048);
        copy16(UI_MAP, intro_fight_message, 192);
        copy16(UI_MAP+12*64, intro_fight_plate, 256);
        counter(15, leader->hp);
        counter(17, leader->pp);
        for (uint16_t i = 0; i < 8; ++i)
            copy16(ENEMY_MAP+(4+i)*64+26, intro_fight_enemy+4*i, 4);
        for (uint16_t i = 0; i < 5; ++i)
            copy16(ENEMY_MAP+(21+i)*64+26, intro_fight_target_enemy+4*i, 4);
        IO(8) = 0x1880;
        IO(10) = 0x1981;
        IO(12) = 0x1a0a;
        IO(0x10) = IO(0x12) = IO(0x14) = IO(0x16) = 0;
        IO(0x18) = 8;
        IO(0x40) = 240;
        IO(0x48) = 7;
        IO(0x4a) = 3;
    } else if (frame == 86 || frame == 87) {
        battle_name(name, frame == 87);
    }
}

static void battle_colors(uint16_t level, uint16_t rotation, uint16_t dim)
{
    volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
    for (uint16_t i = 0; i < 64; ++i) {
        uint16_t j = i;
        if (i >= 49 && i <= 62)
            j = i < 49+rotation ? i+14-rotation : i-rotation;
        uint16_t color = rounded_color(intro_fight_colors[j], level);
        if (dim && i >= 32 && i < 48) color = (color & 0x739c) >> 2;
        pal[i] = color;
    }
}

// SRC: $C0:AF24 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
/* Low word ADC wraps the
 * $0400-per-row phase. Table index X is its high byte. The signed
 * product is pre-scaled at build time; C/N/Z/V do not leave the loop.
 * DMA0 reads from aligned RAM, not Game Pak; line zero is written
 * directly. Line 160 covers the final visible line's HBlank. */
static void wave(uint16_t phase, uint16_t commands, uint16_t target)
{
    uint16_t *lines = (uint16_t *)EB_PAGE_BUFFER;
    uint16_t start = target ? 56 : 48, end = commands ? 109 : 101;
    for (uint16_t y = start; y < end; ++y) {
        uint16_t bias = y >= 96 && !commands ? 55 : 47;
        if (target && y < 96) bias = y < 90 ? 40 : 45;
        uint16_t angle = (4*(y+bias)+phase) & 255;
        lines[y] = 1+bias+intro_fight_wave[angle];
    }
    IO(0x16) = target ? 112 : 0;
    IO(0x44) = (start << 8) | end;
    IO(0x1a) = 0;
    volatile uint32_t *dma = (volatile uint32_t *)0x040000b0;
    dma[0] = (uint32_t)(lines+1);
    dma[1] = 0x0400001a;
    __asm__ volatile("" ::: "memory");
    dma[2] = 0xa2400001u; /* HBlank, repeat, fixed BG2VOFS */
    __asm__ volatile("nop\nnop" ::: "memory");
}

/* Only the one-member command window. Fresh presses can wrap; auto
 * repeat stops at the edge. Use the source graph, not a 3x2 grid. */
static uint16_t move_cursor(uint16_t current, uint16_t keys, uint16_t repeat)
{
    uint16_t direction = keys == 16 ? 0 : keys == 32 ? 1 : keys == 64 ? 2 : 3;
    uint16_t next = intro_fight_links[4*current+direction];
    if (repeat) {
        uint16_t from = intro_fight_cells[current], to = intro_fight_cells[next];
        if ((keys == 16 && to%32 <= from%32) || (keys == 32 && to%32 >= from%32)
                || (keys == 64 && to >= from) || (keys == 128 && to <= from))
            return current;
    }
    return next;
}

/* Transitions are field counts relative to the input, never a playback
 * timeline. The source holds the current cursor until the window opens. */
enum {
    COMMAND, OPEN_1, OPEN_2, OPEN_3, SHOW, TARGET, CANCEL_1, CANCEL_2, RESUME
};

// SRC: $C2:F85C | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
static uint16_t selected_palette(uint16_t clock)
{
    /* AND #$00ff / AND #$0008: BEQ uses Z for the normal palette.
     * N clears; C/V unchanged and not consumed by the selection. */
    return clock & 8;
}

void eb_lamp_battle(const uint8_t *name, const eb_member_t *leader)
{
    for (uint16_t frame = 84; frame <= 151; ++frame) {
        eb_vblank();
        if (!(IO(0x130) & 2)) return;
        battle_load(frame, name, leader);
    }
    fill16((uint32_t)EB_PAGE_BUFFER, 0, 161);
    IO(0x50) = IO(0x54) = 0;
    uint16_t phase = 6, rotation = 0, cycle = 2, blink = 0, printed = 0;
    uint16_t selection = 0, held = 0, delay = 0;
    uint16_t mode = COMMAND, previous = 0;
    uint16_t clock = intro_fight_clock[0];
    for (uint16_t t = 0;;) {
        uint16_t pad = ~IO(0x130), pressed = pad & ~previous;
        previous = pad;
        if (mode == COMMAND && (pressed & 2)) return;
        uint16_t target = mode == SHOW || mode == TARGET || mode == CANCEL_1;
        /* The source holds the wave while replacing the dialogue box.
         * Keep its palette clock separate from the scanline phase. */
        if (t == 1 || t == 131 || mode == RESUME) phase += 4;
        else if (t && t != 121 && (t <= 122 || t >= 130)
                 && mode != OPEN_1 && mode != OPEN_2 && mode != CANCEL_1) phase += 2;
        if (t && (t <= 122 || t >= 130) && mode != OPEN_2 && mode != OPEN_3
                && ++cycle == 5) {
            cycle = 0;
            if (++rotation == 14) rotation = 0;
        }
        /* Unlike the wave, the OAM field clock never pauses for windows. */
        battle_colors(t < 28 ? 1+t/2 : 15, rotation, target && selected_palette(clock));
        ++clock;
        if (t < 123) {
            /* $F7:F44F default speed: bullet, first character, then
             * one character every two ticks including spaces. */
            uint16_t count = t < 2 ? t+1 : t/2+2;
            while (printed < count && printed+1u < sizeof(intro_fight_offsets)/2) {
                for (uint16_t i = intro_fight_offsets[printed]; i < intro_fight_offsets[printed+1]; ++i)
                    ink(1, intro_fight_text[i], 1);
                ++printed;
            }
        } else if (t == 123) {
            fill16(UI_MAP, 0, 192);
        } else if (mode >= OPEN_1 && mode <= OPEN_3) {
            ++mode;
        } else if (mode == SHOW || mode == TARGET) {
            if (mode == SHOW) {
                copy16(UI_MAP, intro_fight_menu, 96);
                copy16(UI_MAP+3*64, intro_fight_target, 128);
            }
            mode = pressed & 2 ? CANCEL_1 : TARGET;
        } else if (mode == CANCEL_1) {
            mode = CANCEL_2;
        } else if (mode == CANCEL_2) {
            copy16(UI_MAP, intro_fight_menu, 192);
            fill16(UI_MAP+6*64, 0, 32);
            blink = held = 0;
            mode = RESUME;
        } else if (t >= 130) {
            mode = COMMAND;
            volatile uint16_t *map = (volatile uint16_t *)UI_MAP;
            uint16_t cell = intro_fight_cells[selection];
            /* Movement publishes the solid cursor one field before
             * restarting its ten-on/ten-off blink timer. */
            if (t == 130 || blink == 20) copy16(UI_MAP, intro_fight_menu, 192);
            uint16_t index = blink >= 10 && blink < 20 ? 2 : 0;
            map[cell] = intro_fight_cursor[index];
            map[cell+32] = intro_fight_cursor[index+1];
            if (++blink >= 20) blink = 0;
            uint16_t keys = pad & 0xf0;
            if ((pressed & 1) && (selection == 0 || selection == 4)) {
                mode = OPEN_1; /* Bash / Check; no action resolution yet */
            } else if (keys && !(keys & (keys-1))) {
                if (keys != held || !--delay) {
                    selection = move_cursor(selection, keys, keys == held);
                    delay = keys == held ? 4 : 21;
                    blink = 20;
                }
            }
            held = keys;
        }
        wave(phase, t >= 130, target);
        IO(0) = 0x2700;
        eb_vblank();
        IO(0xba) = 0;
        if (t < 132) ++t;
    }
}
