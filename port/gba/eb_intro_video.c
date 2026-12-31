/* Beginnings' two additive 256x256 layers and a rolling text plane. */
#include "../eb_intro.h"
#include "../eb_party.h"
#include "../eb_save.h"
#include "eb_intro_art.h"
#include "eb_onett.h"

#include "eb_video.h"

/* One foreground owns the field at a time. Keep the live queue in the
 * intro that created it; door and delayed effects share this IWRAM state. */
struct {
    eb_event_queue_t *queue;
    eb_opening_events_t events;
} eb_active_field;

static void field_control(eb_event_queue_t *queue)
{
    eb_active_field.queue = queue;
    eb_opening_control(queue, &eb_active_field.events);
}

/* Initial dry rooms only. When a streamed row and column both change,
 * $002C can still be zero at VBlank, leaving the last scroll published.
 * The observed EBBR northbound transfer completes in the same field. */
static uint16_t hold_scroll(uint32_t x, uint32_t y, const eb_walk_position_t *to, uint16_t ebb)
{
    return (x >> 19) != (to->x >> 19) && (y >> 19) != (to->y >> 19)
           && (!ebb || to->y > y);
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

extern void eb_lamp_battle(const uint8_t *name, const eb_member_t *leader);

static uint32_t wait_frame(void)
{
    eb_vblank();
    return IO(0x130) & 2;
}

/* EBBR subtract-half color math. Scale both the scene and the fixed
 * yellow (4,4,0) before subtraction. The reference's red subtraction
 * drops the fixed operand's low bit. The lamp is exempt from the mask. */
static void swirl_palette(uint16_t level)
{
    volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
    uint16_t green = rounded_color(4, level), red = green & ~1u;
    for (uint16_t i = 0; i < sizeof(intro_room_colors)/2; ++i) {
        uint16_t c = rounded_color(intro_room_colors[i], level);
        uint16_t r = c & 31, g = (c >> 5) & 31;
        uint16_t dark = ((r > red ? r-red : 0) >> 1)
                      | (((g > green ? g-green : 0) >> 1) << 5)
                      | ((c >> 1) & 0x3c00);
        pal[i] = c;
        pal[64+i] = pal[256+i] = dark;
    }
}

/* Use OBJ windows instead of splitting scrolling text BG renders at
 * narrow WIN0/1 boundaries. All 12 masks share one 1D OBJ tile pool.
 * Expand up to 1024 changed eight-pixel rows during each update. */
static void __attribute__((section(".iwram"), noinline, long_call))
swirl_mask(uint16_t index)
{
    volatile uint16_t *tiles = (volatile uint16_t *)0x06010000;
    for (uint16_t i = intro_swirl_starts[index]; i < intro_swirl_starts[index+1]; i += 2) {
        uint16_t off = 2*intro_swirl[i], bits = intro_swirl[i+1];
        tiles[off] = intro_swirl_bits[bits & 15];
        tiles[off+1] = intro_swirl_bits[bits >> 4];
    }
}

/* $C4:AA8E alternates two channels at $C0:B0B8 every other frame.
 * The empty mask already coincides with the last two field frames.
 * BG3 shares BG1's scrolling map, but uses the shadow charblock.
 * A masked 16x32 OBJ mirrors the BG0 leader in the dark palette. */
static void beginnings_swirl(eb_intro_t *intro, uint16_t pose)
{
    volatile uint16_t *obj = (volatile uint16_t *)0x07000000;
    for (uint16_t i = 0; i < 12; ++i) {
        obj[i*4] = 0x0800 | (i/4)*64;
        obj[i*4+1] = 0xc000 | (i%4)*64;
        obj[i*4+2] = i*64;
    }
    for (uint16_t i = 13; i < 128; ++i) obj[i*4] = 0x200;
    obj[48] = 0xa000 | 55; /* tall, 8bpp */
    obj[49] = 0x8000 | 112;
    obj[50] = 768 | ((IO(8) & 1) << 10);
    for (uint16_t i = 0; i < 8; ++i)
        copy16(0x06016000+64*i, intro_room_tiles+32*intro_actors[pose*8+i], 32);
    IO(14) = 0x5986;
    IO(0x4a) = 0x1c07; /* inside: OBJ, BG3, BG2; outside: BG2, BG1, BG0 */
    for (uint16_t frame = 0; frame < 83; ++frame) {
        if (!(frame & 1) && frame < 44)
            swirl_mask(1+frame/2);
        if (!frame || frame >= 69) swirl_palette(frame < 69 ? 15 : 83-frame);
        IO(0) = 0x9f40;
        if (!wait_frame()) return;
    }
    eb_blackout();
    intro->phase = EB_INTRO_BATTLE_PENDING;
}

static void beginnings_room(eb_intro_t *intro)
{
    volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
    /* The first completed frame after $C4:9E58 is +1. Reuse the
     * black intervals to prepare Mode 4, then the new Mode 0 tile pool. */
    for (uint16_t t = 31; t < 709; ++t) {
        if (!wait_frame()) return;
        if (t == 31) {
            eb_blackout();
            fill16(0x06000000, 0, 240*160/2);
            copy16(0x06000000+240*(103-32), intro_caption, sizeof(intro_caption)/2);
            pal[0] = 0;
        }
        if (t >= 273 && t < 537) {
            uint16_t level = t < 315 ? 1+(t-273)/3 : t < 495 ? 15 : 14-(t-495)/3;
            pal[1] = rounded_color(0x6fff, level);
            IO(0x50) = IO(0x54) = 0;
            IO(0) = 0x404;
        }
        if (t == 537) {
            eb_blackout();
            copy16(0x06000000, intro_room_tiles, sizeof(intro_room_tiles)/2);
            fill16(0x0600c000, 0, 5*1024);
            copy16(0x0600c800, intro_room_map, 512);
            /* Separate BG2 for the lamp. A 512px map prevents a
             * duplicate wrapping in from the opposite side. */
            volatile uint16_t *obj = (volatile uint16_t *)0x0600d800;
            for (uint16_t i = 0; i < 8; ++i)
                obj[(i/2)*32+i%2] = intro_lamp[i];
            IO(8) = 0x1880;
            IO(10) = 0x5982;
            IO(12) = 0x5b80;
            IO(0x10) = 0;
            IO(0x12) = 1; /* actor top at source y=87, not Onett's 88 */
        }
        /* Spread the shadow copy across the existing black interval. */
        if (t >= 538 && t < 602) {
            volatile uint16_t *shadow = (volatile uint16_t *)0x06004000;
            uint16_t start = (t-538)*128;
            for (uint16_t i = start; i < start+128 && i < sizeof(intro_room_tiles)/2; ++i)
                shadow[i] = intro_room_tiles[i]+0x4040;
        }
        if (t == 602) fill16(0x06010000, 0, 12*1024);
        if (t == 707 && !eb_intro_loaded(intro)) return;
    }

    eb_walk_position_t pos = {(uint32_t)intro->x << 16, (uint32_t)intro->y << 16};
    uint16_t hold = 0;
    eb_lamp_t lamp;
    eb_lamp_start(&lamp);
    field_control(&intro->queue);
    uint16_t encounter = 0;
    uint16_t facing = intro->direction, ticks = 6;
    uint16_t pose = 2*facing, queued = pose, fade = 0;
    while (wait_frame()) {
        if (fade <= 28) {
            if (!(fade & 1))
                for (uint16_t i = 0; i < sizeof(intro_room_colors)/2; ++i)
                    pal[i] = rounded_color(intro_room_colors[i], 1+fade/2);
            IO(0x50) = IO(0x54) = 0;
            IO(0) = 0x700;
            ++fade;
        }
        /* Room origin (7936,3328); crop (8,32), leader (128,112).
         * The camera displays last tick's position. The new sprite
         * reaches the display one tick later than its movement. */
        if (!hold) {
            IO(0x1c) = IO(0x14) = (pos.x >> 16)-(7936+120);
            IO(0x1e) = IO(0x16) = (pos.y >> 16)-(3328+79);
            IO(0x18) = (pos.x >> 16)-(lamp.pos.x >> 16)-112;
            IO(0x1a) = (pos.y >> 16)-(lamp.pos.y >> 16)-55;
            IO(8) = 0x1880 | ((pos.y >> 16) < (lamp.pos.y >> 16));
        }
        volatile uint16_t *actor = (volatile uint16_t *)0x0600c000;
        for (uint16_t i = 0; i < 8; ++i)
            actor[(7+i/2)*32+14+i%2] = intro_actors[pose*8+i];
        if (fade <= 8) continue; /* first controllable tick +717 */
        if (intro->phase == EB_INTRO_LAMP) {
            /* $CF:0E48 takes the cold $F6:A880 branch, not the room
             * warp. The foreground now owns movement until contact. */
            if (encounter == 1) {
                intro->resume = eb_door_step(eb_active_field.queue, &eb_active_field.events,
                                             0xe48, encounter);
                if (!intro->resume || !eb_active_field.events.lamp_started) return;
            }
            if (encounter == 44) pose = 4; /* turn east */
            if (encounter >= 39 && !eb_lamp_step(&lamp, &pos, intro_vectors, intro_slopes)
                    && encounter >= 221) {
                beginnings_swirl(intro, pose);
                return;
            }
            ++encounter;
            continue;
        }
        pose = queued;
        uint16_t dir = eb_field_direction(~IO(0x130), eb_active_field.queue->pending);
        uint32_t x = pos.x, y = pos.y;
        uint32_t moved = eb_walk_field(&pos, intro_collision, dir, ebbr_objects);
        hold = hold_scroll(x, y, &pos, 1);
        if (moved == EB_DOOR_RECORD(0xe48) &&
            eb_door_step(eb_active_field.queue, &eb_active_field.events, (uint16_t)moved, 0)) {
            intro->phase = EB_INTRO_LAMP;
            encounter = 1;
            pose = facing*2;
            continue;
        }
        if (dir < 8 && facing != dir)
            facing = dir;
        else
            ticks = moved == 1 ? (ticks+1) & 15 : ticks & 7;
        queued = facing*2+(ticks >> 3);
    }
}

static void beginnings(eb_intro_t *intro)
{
    if (intro->phase != EB_INTRO_SCENE_LOAD || intro->bg_a != 0x122 || intro->bg_b != 0x121)
        return;
    load_layers();
    eb_intro_loaded(intro);
    uint16_t line = 0, next = 0;
    for (uint16_t frame = intro_starts[0]; frame < intro_starts[30]+30; ++frame) {
        if (!wait_frame()) return; /* Development exit to party preview. */
        if (frame <= intro_starts[0]+16)
            brightness(frame-intro_starts[0]);
        if (frame >= intro_starts[30])
            brightness(15-(frame-intro_starts[30])/2);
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
    beginnings_room(intro);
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

/* At conservative Game Pak timing the longest caption otherwise runs
 * into the next VBlank. crt0 copies this inner loop to IWRAM at boot. */
static uint16_t __attribute__((section(".iwram"), noinline, long_call))
caption_char(uint8_t *dst, uint16_t x, uint8_t code)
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
    uint8_t *dst = EB_PAGE_BUFFER;
    fill16((uint32_t)dst, 0, 240*16/2);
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
    fill16(0x06000000, 0, 240*160/2);
    copy16(0x06000000+240*(103-32), (const uint16_t *)dst, 240*16/2);
}

static void scale_palette(const uint16_t *colors, uint16_t count, uint16_t level)
{
    volatile uint16_t *pal = (volatile uint16_t *)0x05000000;
    /* Thumb has no divide instruction. For n <= 31*15, multiplying by
     * ceil(65536/15) adds less than 1/15 before truncation, so this
     * gives exactly floor(n/15) for every channel and fade level. */
    const uint32_t scale = level * 4370u;
    for (uint16_t i = 0; i < count; ++i) {
        uint32_t c = colors[i];
        uint32_t r = ((c & 31u) * scale) >> 16;
        uint32_t g = (((c >> 5) & 31u) * scale) >> 16;
        uint32_t b = (((c >> 10) & 31u) * scale) >> 16;
        pal[i] = (uint16_t)(r | (g << 5) | (b << 10));
    }
    for (uint16_t i = count; i < 256u; ++i)
        pal[i] = 0;
}

static void onett_brightness(uint16_t level)
{
    scale_palette(onett_colors, sizeof(onett_colors)/2, level);
}

static void bedroom_pose(uint16_t pose)
{
    volatile uint16_t *actor = (volatile uint16_t *)0x0600c000;
    for (uint16_t i = 0; i < 8; ++i)
        actor[(7+i/2)*32+14+i%2] = onett_actors[pose*8+i];
}

enum { BED_NIGHT, LANDING, BED_DAY };

static void house_camera(const eb_walk_position_t *pos, uint16_t room)
{
    /* World origins (8000,985), (7424,896), (7936,1024), plus
     * leader anchor (128,112) minus the centered (8,32) crop. */
    static const uint16_t x[] = {8120, 7544, 8056};
    static const uint16_t y[] = {1064, 975, 1103};
    IO(0x14) = (pos->x >> 16)-x[room];
    IO(0x16) = (pos->y >> 16)-y[room];
}

/* Style 7, specialized to $CF:0615 and $CF:04DA. The first traversal
 * runs the $C9:9930 light change; later trips keep the lights on. */
static uint16_t house_door(eb_walk_position_t *pos, const eb_door_record_t *door, uint16_t to)
{
    eb_opening_events_t *events = &eb_active_field.events;
    const uint16_t inks = sizeof(onett_day_colors)/2;
    uint16_t first = !events->lights_on;
    uint16_t start = first ? 107 : to == BED_DAY ? 105 : 104;
    uint16_t end = first ? 192 : start+28;
    uint16_t black = to == BED_DAY ? 43 : 44;
    for (uint16_t t = 1; t <= end; ++t) {
        if (!wait_frame()) return 0;
        if (!eb_door_step(eb_active_field.queue, events, door->offset, t)) return 0;
        if (t == 2) bedroom_pose(3+2*door->facing);
        if (t >= black-19 && t < black) {
            IO(0x50) = 0xc3;
            IO(0x54) = (t+20-black)*16/20;
        }
        if (t == black) {
            /* Forced blank is white on GBA. Show the black backdrop
             * while swapping out the two tilemap blocks instead. */
            IO(0) = 0;
            IO(0x50) = IO(0x54) = 0;
            /* The 256x128 room occupies the first half of block 25;
             * the remaining cells are transparent outside its walls. */
            volatile uint16_t *map = (volatile uint16_t *)0x0600c800;
            for (uint16_t i = 512; i < 2048; ++i) map[i] = 0;
            copy16(0x0600c800, to == LANDING ? onett_hall_map : onett_lit_map, 512);
            pos->x = ((uint32_t)door->x << 16) | (pos->x & 0xffff);
            pos->y = ((uint32_t)door->y << 16) | (pos->y & 0xffff);
            house_camera(pos, to);
        }
        if (t >= start && t <= start+28 && !((t-start) & 1)) {
            scale_palette(first ? onett_lighting : onett_day_colors, inks, 1+(t-start)/2);
            IO(0) = 0x300;
        }
        if (first && events->lights_on && t >= 162)
            copy16(0x05000000, onett_lighting+(t-161)*inks, inks);
    }
    return 1;
}

/* B returns to the development preview. One dry-floor step per VBlank. */
static void bedroom_control(eb_event_queue_t *queue)
{
    field_control(queue);
    eb_walk_position_t pos = {0x1fb89fe0, 0x04528000};
    uint16_t hold = 0;
    uint16_t facing = 6, pose = 12, queued = 12, ticks = 2;
    uint16_t room = BED_NIGHT;
    static const uint8_t *const rings[] = {
        onett_collision, onett_hall_collision, onett_lit_collision
    };
    while (wait_frame()) {
        if (!hold) house_camera(&pos, room);
        bedroom_pose(3+pose);
        pose = queued;
        uint16_t dir = eb_field_direction(~IO(0x130), queue->pending);
        uint32_t x = pos.x, y = pos.y;
        uint32_t moved = eb_walk_field(&pos, rings[room], dir, ebgsb_objects);
        hold = room == BED_NIGHT && hold_scroll(x, y, &pos, 0);
        if (moved == EB_DOOR_RECORD(room == LANDING ? 0x4da : 0x615) &&
            eb_door_step(queue, &eb_active_field.events, (uint16_t)moved, 0)) {
            eb_door_record_t door;
            if (!eb_door_find(EB_GAME_EBGSB, (uint16_t)moved, &door) ||
                door.style != 7 || !eb_door_allowed(&door, 0, 0)) return;
            uint16_t next = room == LANDING ? BED_DAY : LANDING;
            if (!house_door(&pos, &door, next)) return;
            room = next;
            hold = 0;
            facing = door.facing;
            pose = queued = 2*facing;
            ticks = 0;
            continue;
        }
        /* Dismount ends on step 18. The actor reaches the screen two
         * fields after input. Turning preserves the previous foot phase. */
        if (dir < 8 && facing != dir)
            facing = dir;
        else
            ticks = moved == 1 ? (ticks+1) & 15 : ticks & 7;
        queued = facing*2+(ticks >> 3);
    }
}

/* $C5:E70B route after the house caption. BG0 is the centered actor;
 * BG1 scrolls the room independently, including the scripted dismount.
 * Both share the same 8bpp tile pool. No player input drives this walk. */
static void bedroom(uint16_t frame, eb_event_queue_t *queue)
{
    volatile uint16_t *actor = (volatile uint16_t *)0x0600c000;
    volatile uint16_t *room = (volatile uint16_t *)0x0600c800;
    copy16(0x06000000, onett_room_tiles, sizeof(onett_room_tiles)/2);
    copy16(0x0600c800, onett_room_map, sizeof(onett_room_map)/2);
    for (uint16_t i = 0; i < 1024; ++i) actor[i] = 0;
    IO(8) = 0x1880;
    IO(10) = 0x5981; /* 64x32, west wall wraps through block 26 */
    IO(0x10) = IO(0x12) = 0;
    uint16_t quake = 0, y = 32, bed = 0xffff;
    while (frame < 3006) {
        if (!wait_frame()) return;
        ++frame;
    }
    for (; frame < 3925; ++frame) {
        if (!wait_frame()) return;
        if (frame <= 3034 && !(frame & 1))
            scale_palette(onett_room_colors, sizeof(onett_room_colors)/2, 1+(frame-3006)/2);
        if (quake < sizeof(onett_quake) && frame == 3693+onett_quake[quake]) {
            y = onett_quake[quake+1];
            quake += 2;
        }
        uint16_t x = 16;
        if (frame < 3894) {
            uint16_t pose = 0;
            if (frame >= 3702)
                pose = frame >= 3761 && (frame-3761)%72 < 24 ? 2 : 3;
            else if (frame >= 3671)
                pose = 2; /* final sleep pose held through initial impact */
            else if (frame >= 3047)
                pose = (frame-3047)%72 < 48 ? 1 : 2;
            if (bed != pose) {
                bed = pose;
                for (uint16_t i = 0; i < 12; ++i)
                    room[(11+i/4)*32+16+i%4] = onett_beds[12*bed+i];
            }
        } else {
            if (frame == 3894)
                for (uint16_t i = 0; i < 12; ++i) {
                    uint16_t p = (11+i/4)*32+16+i%4;
                    room[p] = onett_room_map[p];
                }
            x = frame < 3910 ? 3910-frame : 0;
            y = frame < 3915 ? 32 : 42;
            uint16_t pose = frame == 3895 ? 1 : frame == 3910 || frame == 3911 ? 2 : 0;
            bedroom_pose(pose);
        }
        IO(0x14) = x;
        IO(0x16) = y;
        IO(0) = 0x300;
    }
    bedroom_control(queue);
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
    bedroom(frame, &intro->queue);
}

void eb_intro_video(eb_intro_t *intro, const uint8_t *name, const eb_member_t *leader)
{
    if (intro->phase == EB_INTRO_SCENE_LOAD) {
        beginnings(intro);
        if (intro->phase == EB_INTRO_BATTLE_PENDING)
            eb_lamp_battle(name, leader);
    } else if (intro->phase == EB_INTRO_WORLD_LOAD)
        onett(intro, name);
    eb_active_field.queue = 0;
    IO(0) = 128;
    IO(0x50) = IO(0x52) = 0;
    for (uint16_t i = 8; i <= 0x1e; i += 2)
        IO(i) = 0;
}
