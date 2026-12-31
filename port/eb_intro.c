#include "eb_intro.h"
#include "eb_save.h"

// SRC: $C0:404F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// SRC: $C0:54C9 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
#ifdef EB_COMPILED_FIELD
typedef struct {
    uint16_t offset, column, row;
} eb_door_key_t;

typedef struct {
    uint32_t script;
    uint16_t gate;
    uint8_t facing, style;
} eb_door_effect_t;

#include "eb_field.h"

/* $C0:6AF2 masks the high bit before addressing a bank $CF record.
 * The generated arrays retain unique offsets in ascending order. */
uint16_t eb_door_find(uint16_t game, uint16_t offset, eb_door_record_t *out)
{
    if (!out || game > EB_GAME_EBGSB) return 0;
    const eb_door_key_t *doors = game == EB_GAME_EBBR ? ebbr_doors : ebgsb_doors;
    uint16_t lo = 0, hi = game == EB_GAME_EBBR ? sizeof(ebbr_doors)/sizeof(*doors)
                                              : sizeof(ebgsb_doors)/sizeof(*doors);
    offset &= 0x7fff;
    while (lo < hi) {
        uint16_t mid = lo + (hi-lo)/2;
        if (doors[mid].offset == offset) {
            uint16_t column = doors[mid].column, row = doors[mid].row;
            uint16_t index = (column >> 11) | ((row >> 11) << 5);
            const eb_door_effect_t *effect = (game == EB_GAME_EBBR ? ebbr_effects : ebgsb_effects) + index;
            out->script = effect->script;
            out->offset = offset;
            out->gate = effect->gate;
            out->x = (column & 0x7ff) << 3;
            out->y = (row & 0x7ff) << 3;
            out->facing = effect->facing;
            out->style = effect->style;
            return 1;
        }
        if (doors[mid].offset < offset) lo = mid+1;
        else hi = mid;
    }
    return 0;
}

/* $C0:6C6B..6C92, M16/X16, DBR=$7E, PBR=$C0. After running the script,
 * BEQ accepts zero. Otherwise $C2:1628 reads a one-based flag and the
 * unsigned CMP/BEQ requires it clear below $8000 and set above $8000. */
uint16_t eb_door_allowed(const eb_door_record_t *door, const uint8_t *flags, uint16_t bytes)
{
    if (!door) return 0;
    if (!door->gate) return 1;
    uint16_t index = (door->gate & 0x7fff)-1;
    if (!flags || (index >> 3) >= bytes) return 0;
    return ((flags[index >> 3] >> (index & 7)) & 1u) == (door->gate >> 15);
}

uint16_t eb_walk_direction(uint16_t keys)
{
    return eb_field_direction(keys, 0);
}
#else
uint16_t eb_field_surface(const uint8_t *ring, uint16_t column, uint16_t row,
                          uint16_t *object)
{
    uint16_t tile = ring[(row & 63)*64 + (column & 63)];
    if (object && (tile & 0x10)) {
        object[0] = column;
        object[1] = row;
    }
    return tile;
}
#endif

// SRC: $C0:7477 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
/* First CMP/BEQ match in source order. Pack the stored kind and argument
 * together. M8 A.low=$ff maps to UINT32_MAX. No C/N/Z/V output is used. */
uint32_t eb_map_object(const uint16_t *map, uint16_t column, uint16_t row)
{
    if (!map || column >= 1024 || row >= 1280) return UINT32_MAX;
    uint16_t sector = (row & ~31u) + (column >> 5);
    uint16_t key = ((row & 31) << 5) | (column & 31);
    for (uint16_t i = map[sector]; i < map[sector+1]; i += 2) {
        if ((map[i] & 1023) == key)
            return ((uint32_t)(map[i] >> 10) << 16) | map[i+1];
    }
    return UINT32_MAX;
}

/* Both initial rooms: style zero, no water or speed boost. A=direction, X=surface
 * flags, caller D+14 holds the coordinate. The two CLC/ADC chains at
 * $C0:3000 and $C0:3288 each propagate low-word carry to the high word.
 * Unsigned addition wraps both words; N/Z/V and final C are not consumed.
 * The source tables are at DBR:4DD6 and DBR:4F96 (vertical rotated by 6). */
// SRC: $C0:2D8F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
uint32_t eb_walk_x(uint32_t x, uint16_t direction)
{
    static const int32_t speed[8] = {0, 63718, 90112, 63718, 0, -63718, -90112, -63718};
    return direction < 8 ? x + (uint32_t)speed[direction] : x;
}

// SRC: $C0:3017 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
uint32_t eb_walk_y(uint32_t y, uint16_t direction)
{
    return direction < 8 ? eb_walk_x(y, (direction+6) & 7) : y;
}

/* $C0:54C9: 8px cells in the loaded map, wrapping on both axes. */
static uint8_t surface(const uint8_t *ring, uint16_t x, uint16_t y)
{
    return eb_field_surface(ring, x >> 3, y >> 3, 0);
}

/* $C0:5769, offsets from $C2:00B9/C5. Bit i records a blocked
 * sample; the surface byte also includes non-blocking terrain flags. */
static uint16_t contacts(const uint8_t *ring, uint16_t x, uint16_t y,
                         uint16_t mask, uint16_t *flags, uint16_t *object)
{
    static const int16_t dx[] = {-8, 0, 7, -8, 0, 7};
    uint16_t hits = 0;
    *flags = 0;
    for (uint16_t i = 0; i < 6; ++i) {
        if (!(mask & (1u << i))) continue;
        uint16_t u = x+dx[i], v = y+(i < 3 ? 0 : 7);
        uint8_t tile = eb_field_surface(ring, u >> 3, v >> 3, object);
        *flags |= tile;
        if (tile & 0xc0) hits |= 1u << i;
    }
    return hits;
}

/* $C0:57E8/583C. A centered obstruction stops the lookahead. An
 * isolated corner can slide the leader into the opposite diagonal. */
static uint16_t vertical_slide(uint16_t hits, uint16_t x, uint16_t dir)
{
    uint16_t row = dir ? hits >> 3 : hits;
    if (row == 1) return dir ? 3 : 1;
    if (row == 4 || (row == 6 && !(x & 7))) return dir ? 5 : 7;
    /* South actually compares the unshifted mask against 7, not 56. */
    return hits == 7 || row == 2 ? 0xff00 : 0xffff;
}

/* $C0:5890/59EF. A second probe four pixels ahead may steer around
 * an obstacle, but must not block a clear first probe. */
static uint16_t horizontal_slide(const uint8_t *ring, uint16_t x, uint16_t y,
                                 uint16_t dir, uint16_t *flags, uint16_t *object)
{
    uint16_t east = dir == 2;
    int16_t step = east ? 4 : -4;
    uint16_t mask = east ? 36 : 9;
    uint16_t hits = contacts(ring, x, y, mask, flags, object);
    uint16_t ahead = !hits;
    if (ahead) {
        uint16_t unused;
        x += step;
        hits = contacts(ring, x, y, mask, &unused, object);
        if (!hits) return dir;
    }
    if (hits == mask && (y & 7)) return ahead ? dir : 0xffff;
    uint16_t above = surface(ring, x+step, y-2) & 0xc0;
    uint16_t below = surface(ring, x+step, y+9) & 0xc0;
    uint16_t up = east ? 1 : 7, down = east ? 3 : 5;
    if (hits == mask && !above && !below) return up;
    if ((hits & 7) && !below) return down;
    if ((hits & 56) && !above) return up;
    return ahead ? dir : 0xffff;
}

// SRC: $C0:5B7B | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
/* Both initial rooms: A=x, X=y, D+14=direction. Unsigned comparisons
 * model CMP/BCS and BEQ; 16-bit coordinates wrap. No arithmetic flags
 * escape the call. $FFFF/$FF00 preserve the blocking bits in A. */
static uint16_t map_collision(const uint8_t *ring, uint16_t x, uint16_t y,
                              uint16_t *direction, uint16_t *object)
{
    if (!ring || !direction || *direction > 7) return 0xc0;
    uint16_t dir = *direction, flags, slide;
    if (dir & 1) {
        /* $C0:5B4E, masks $C2:00D1. */
        contacts(ring, x, y, (dir & 2) ? 51 : 30, &flags, object);
        return flags;
    }
    if (dir & 2) {
        slide = horizontal_slide(ring, x, y, dir, &flags, object);
    } else {
        uint16_t mask = dir ? 56 : 7;
        slide = vertical_slide(contacts(ring, x, y, mask, &flags, object), x, dir);
        if (slide == 0xffff && (dir ? (y & 7) > 3 : (y & 7) < 5)) {
            /* Vertical retries clear TEMP, then increment SET to two,
             * so the second contact mask does not republish flags. */
            uint16_t hits = contacts(ring, x, y+(dir ? 4 : -4), mask, &flags, 0);
            flags = 0;
            slide = vertical_slide(hits, x, dir);
        }
    }
    if (slide >= 0xff00) return flags;
    *direction = slide;
    return flags & 0x3f;
}

uint16_t eb_walk_collision(const uint8_t *ring, uint16_t x, uint16_t y,
                           uint16_t *direction)
{
    return map_collision(ring, x, y, direction, 0);
}

#ifndef EB_COMPILED_FIELD
uint16_t eb_walk_direction(uint16_t keys)
{
    /* Style zero, no pending interaction. Exact CMP/BEQ combinations
     * translated from SNES pad bits to GBA right/left/up/down. */
    switch (keys & 0xf0) {
    case 0x40: return 0;
    case 0x50: return 1;
    case 0x10: return 2;
    case 0x90: return 3;
    case 0x80: return 4;
    case 0xa0: return 5;
    case 0x20: return 6;
    case 0x60: return 7;
    default: return 0xffff;
    }
}
#endif

// SRC: $C0:449B | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
uint16_t eb_walk_step(eb_walk_position_t *pos, const uint8_t *ring, uint16_t dir)
{
    return eb_walk_to_door(pos, ring, dir, 0);
}

static uint32_t walk(eb_walk_position_t *pos, const uint8_t *ring, uint16_t dir,
                     const uint16_t *door, const uint16_t *map)
{
    /* Normal bedroom path only, with no NPC overlap. $C0:4613 compares
     * directions; a slide recomputes BOTH axes from the unmodified origin,
     * not from the rejected candidate. AND #$C0 gates the paired stores. */
    if (!pos || !ring || dir > 7) return 0;
    uint32_t x = eb_walk_x(pos->x, dir), y = eb_walk_y(pos->y, dir);
    uint16_t final = dir;
    uint16_t object[2];
    object[0] = object[1] = 0xffff;
    uint16_t flags = map_collision(ring, x >> 16, y >> 16, &final, object);
    /* $C0:7526 type 2 overrides even a clear first horizontal probe.
     * Each title supplies its own verified contact and dispatches it. */
    if (door && object[0] == door[0] && object[1] == door[1]) return 2;
    if (map && object[0] != 0xffff) {
        uint32_t record = eb_map_object(map, object[0], object[1]);
        if ((record >> 16) == 2) return record;
    }
    if (flags & 0xc0)
        return 0;
    pos->x = final == dir ? x : eb_walk_x(pos->x, final);
    pos->y = final == dir ? y : eb_walk_y(pos->y, final);
    return 1;
}

uint16_t eb_walk_to_door(eb_walk_position_t *pos, const uint8_t *ring, uint16_t dir,
                         const uint16_t *door)
{
    return walk(pos, ring, dir, door, 0);
}

uint32_t eb_walk_field(eb_walk_position_t *pos, const uint8_t *ring, uint16_t dir,
                       const uint16_t *map)
{
    return walk(pos, ring, dir, 0, map);
}

void eb_lamp_start(eb_lamp_t *lamp)
{
    /* $F8:6F76, new-game lamp on the bedside table. */
    lamp->pos.x = 0x1f6c8000u;
    lamp->pos.y = 0x0d5d8000u;
    lamp->tick = lamp->center_x = lamp->center_y = 0;
    lamp->rise = -128;
}

// SRC: $C4:1FFF | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
/* $C4:1FFF/$C4:213F. M16/X16 DBR=$7E. A's top six bits select
 * an unsigned magnitude. The 8-bit products plus carry truncate before
 * quadrant negation. The $100 equality shortcut returns X unchanged. */
static int32_t component(uint16_t scale, uint16_t radius, uint16_t negative)
{
    int32_t v = ((uint32_t)scale*radius) >> 8;
    return negative ? -v : v;
}

// SRC: $C4:1EFF | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
/* $C4:1EFF, called by $C4:6ADB. On this approach the lamp is always
 * northeast of the player and the deltas fit in a byte. The unsigned
 * CMP/BCC tests of the truncated quotient are equivalent to comparing
 * cross-products (no ARM7 divide). Return the top six bits of A. */
static uint16_t lamp_heading(uint16_t dx, uint16_t dy, const uint16_t *slopes)
{
    uint16_t i = 0;
    while (i < 16 && ((uint32_t)dy << 8) >= (uint32_t)dx*slopes[i])
        ++i;
    return 48-i;
}

// SRC: $80:98A0 | ENTRY M=16 X=16 | DBR=$7E PBR=$80
// SRC: $80:98AE | ENTRY M=16 X=16 | DBR=$7E PBR=$80
// SRC: $80:9FC8 | ENTRY M=16 X=16 | DBR=$7E PBR=$80
// SRC: $F8:6EC5 | ENTRY M=16 X=16 | DBR=$7E PBR=$F8
// SRC: $C4:7044 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
uint16_t eb_lamp_step(eb_lamp_t *lamp, const eb_walk_position_t *leader,
                      const uint16_t vectors[112], const uint16_t slopes[16])
{
    eb_walk_position_t *p = &lamp->pos;
    uint16_t t = lamp->tick;
    if (t < 48) {
        /* $80:98A0/98AE, script 2B/2C: CLC/ADC signed pixel offsets.
         * $80:9FC8 propagates each fractional carry into the integer
         * word. The last iteration zeros velocity before integration. */
        if (!t) p->y &= 0xffff0000u; /* initial velocity setup */
        p->x += ((t+1) & 2) ? -0x20000u : 0x20000u;
        p->y += (t & 2) ? 0x20000u : -0x20000u;
        if ((t & 3) == 3) lamp->rise += 11;
        if (t < 47) {
            p->y += (uint32_t)lamp->rise << 8;
            ++lamp->tick;
            return 1;
        }
        lamp->rise = 0;
        lamp->center_x = p->x >> 16;
        lamp->center_y = p->y >> 16;
    }
    if (t < 167) {
        /* $F8:6EC5. The first radius-zero update shares the final
         * shake tick. Sign-extend each high byte; replace only the
         * integer coordinates, preserving fractions for the charge. */
        uint16_t k = t-47;
        uint16_t d = (uint16_t)(k*0xf555u) >> 10;
        int32_t x = component(vectors[d], k*50, d >= 33);
        int32_t y = component(vectors[48+d], k*50, d < 16 || d >= 49);
        p->x = ((uint32_t)lamp->center_x << 16) + (((uint32_t)x << 8) & 0xffff0000u)
               + (p->x & 0xffff);
        p->y = ((uint32_t)lamp->center_y << 16) + (((uint32_t)y << 8) & 0xffff0000u)
               + (p->y & 0xffff);
    } else {
        /* $C4:7044: negative X velocity's low byte is ORed with $FF.
         * $C4:718A..71C9 stops when both deltas are strictly below 16.
         * No N/V/C output escapes these projected movement updates. */
        uint16_t dx = (p->x >> 16)-(leader->x >> 16);
        uint16_t dy = (leader->y >> 16)-(p->y >> 16);
        if (dx < 16 && dy < 16) return 0;
        uint16_t d = lamp_heading(dx, dy, slopes);
        p->x += ((uint32_t)component(vectors[d], 0x600, 1) << 8) | 255u;
        p->y += (uint32_t)component(vectors[48+d], 0x600, 0) << 8;
    }
    ++lamp->tick;
    return 1;
}

// SRC: $C0:64E3 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
#ifndef EB_COMPILED_FIELD
/* ROM-free host equivalents. Cartridge links use the decoded record
 * transfers emitted in eb_field.h, with the same native queue layout. */
void eb_queue_event(eb_event_queue_t *queue, uint16_t kind, uint32_t script)
{
    /* CMP/BEQ suppresses the current kind, not the most recent enqueue.
     * The source masks the increment to two bits and has no full check. */
    if (kind == queue->current)
        return;
    uint16_t slot = queue->write & 3;
    queue->kinds[slot] = kind;
    queue->scripts[slot] = script;
    queue->write = (slot + 1) & 3;
    queue->pending = 1;
}

static uint16_t eb_queue_head_kind(const eb_event_queue_t *queue)
{
    return queue->kinds[queue->read & 3];
}

static uint32_t eb_queue_head_script(const eb_event_queue_t *queue)
{
    return queue->scripts[queue->read & 3];
}
#endif

/* $C0:6B3D, M16/X16, DBR=$7E PBR=$C0. Before a warp, drain the
 * nonempty ring, preserving only kind 10. The signed loop limit
 * (4 - i - 1 >= 0) bounds the scan. A zero script terminates replay
 * but not the drain. No carry/overflow/negative/zero results escape. */
void eb_queue_filter(eb_event_queue_t *queue)
{
    if (!queue || queue->read >= 4 || queue->write >= 4) return;
    uint32_t saved[4];
    uint16_t n = 0;
    while (queue->read != queue->write) {
        if (eb_queue_head_kind(queue) == 10)
            saved[n++] = eb_queue_head_script(queue);
        queue->read = (queue->read + 1) & 3;
    }
    for (uint16_t i = 0; i < n && saved[i]; ++i)
        eb_queue_event(queue, 10, saved[i]);
}

// SRC: $C0:75DD | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
uint32_t eb_queue_take(eb_event_queue_t *queue, uint16_t kind, uint32_t script)
{
    /* Cold map paths only. $C0:75DD consumes one queued event:
     * INC/AND wrap the read index, not the write index. The source does
     * not test pending, clear slots or advance write. Native guards
     * reject null, read>=4, an empty ring (read==write) or a kind/script
     * mismatch (including the script's bank byte) without writes.
     * Return is a native status, not a 65816 register claim. */
    if (!queue)
        return 0;
    const uint16_t slot = queue->read;
    if (slot >= 4 || slot == queue->write || eb_queue_head_kind(queue) != kind ||
        eb_queue_head_script(queue) != script)
        return 0;
    queue->pending = 0;
    queue->current = kind;
    queue->read = (slot + 1) & 3;
    return 1;
}

#ifdef EB_COMPILED_FIELD
/* $C0:7683..769B runs only after the dispatched script has returned.
 * CMP/BEQ publishes whether another event remains. */
static void event_return(eb_event_queue_t *queue)
{
    queue->pending = queue->read != queue->write;
    queue->current = 0xffff;
}

void eb_opening_control(eb_event_queue_t *queue, eb_opening_events_t *events)
{
    event_return(queue); /* cold kind 8 has released the player */
    events->door.enabled = 1;
    events->door.mode = events->door.lock_a = events->door.lock_b = 0;
    events->door.active = events->door.contacts_enabled = 0;
    for (uint16_t i = 0; i < 6; ++i) events->door.contacts[i] = 0;
    events->lights_on = events->lamp_started = 0;
}

/* $C0:75DD..7610 dispatches the head without clearing pending. The
 * cold-map helper above instead projects a completed handoff. */
static uint32_t event_begin(eb_event_queue_t *queue, uint16_t kind, uint32_t script)
{
    if (!queue->pending || queue->read == queue->write || queue->current != 0xffff ||
        eb_queue_head_kind(queue) != kind || eb_queue_head_script(queue) != script)
        return 0;
    queue->current = kind;
    queue->read = (queue->read+1) & 3;
    return 1;
}

// SRC: $C0:6ACA | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
/* One update per displayed field, zero at contact. Only the three
 * verified opening records are bound. $C0:6BFF follows the queued
 * record's script before checking the destination gate. */
uint32_t eb_door_step(eb_event_queue_t *queue, eb_opening_events_t *events,
                      uint16_t offset, uint16_t elapsed)
{
    if (offset != 0xe48 && offset != 0x615 && offset != 0x4da) return 0;
    if (!elapsed) {
        eb_interact_door(queue, &events->door, offset);
        return events->door.active && queue->pending;
    }
    if (elapsed == 1) {
        if (!event_begin(queue, 2, 0xcf0000u | offset)) return 0;
        if (offset == 0xe48) {
            /* $F6:A880: flag 785 clear on this path. The foreground
             * owns the queue throughout the encounter, not a warp. */
            events->lamp_started = 1;
            eb_door_record_t door;
            return eb_door_find(EB_GAME_EBBR, offset, &door) ? door.script : 0;
        }
        if (offset == 0x615 && !events->lights_on)
            eb_queue_event(queue, 10, ebgsb_light_script);
    }
    if (offset == 0xe48) return events->lamp_started;
    if (elapsed == (offset == 0x615 ? 2 : 1)) eb_queue_filter(queue);

    /* Style 7: first west warp returns after 124 fields, repeat
     * west after 121, east after 122. Kind 10 starts one field later. */
    uint16_t warp = offset == 0x4da ? 122 : events->lights_on ? 121 : 124;
    if (elapsed == warp) {
        events->door.active = 0;
        event_return(queue);
    } else if (elapsed == warp+1 && queue->pending) {
        if (!event_begin(queue, 10, ebgsb_light_script)) return 0;
    }
    if (queue->current == 10) {
        /* $C9:9945: wait operand counts from the next script field;
         * lighting and the final script return have distinct barriers. */
        if (elapsed == 126+ebgsb_light_wait) events->lights_on = 1;
        if (elapsed == 192) event_return(queue);
    }
    return 1;
}
#endif

// SRC: $C2:165E | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
uint32_t eb_intro_set_flag(eb_intro_t *intro, uint16_t id, uint16_t value)
{
    /* A=id (one-based), X=value. DEC makes the ID zero-based; three LSRs
     * select the byte at $9C08 and $C0:9231 reduces A modulo 8 for the
     * $C4:562F masks (01,02,04,08,10,20,40,80). SEP #$20 narrows only A,
     * so LDY/BEQ tests the full 16-bit value: zero clears via EOR #$FF
     * and AND, while any nonzero value (including $0100) sets via ORA.
     * One byte is written; REP #$20 and AND #$00FF leave it in A.
     * The source has no range check; rejecting null and IDs outside
     * 1..sizeof(flags)*8 is a native safety guard. Return success, not A. */
    if (!intro || id == 0 || id > sizeof(intro->flags) * 8u)
        return 0;
    const uint16_t index = (uint16_t)(id - 1u);
    uint8_t *flag = &intro->flags[index >> 3];
    const uint8_t mask = (uint8_t)(1u << (index & 7u));
    if (value != 0)
        *flag |= mask;
    else
        *flag &= (uint8_t)~mask;
    return 1;
}

// SRC: $C0:64D4 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
uint32_t eb_intro_prepare(eb_intro_t *intro, uint32_t game, uint32_t speed)
{
    if (!intro || game > EB_GAME_EBGSB || speed < 1 || speed > 3)
        return 0;
    eb_event_queue_t *q = &intro->queue;
#ifdef EB_COMPILED_FIELD
    eb_queue_reset(q);
#else
    q->read = q->write = 0;
    q->current = 0xffff;
#endif
    /* $C0:64D4 leaves pending and the records intact. These zeros
     * come from cold-start RAM, separate from the three reset stores. */
    q->pending = 0;
    for (uint16_t i = 0; i < 4; ++i) {
        q->kinds[i] = 0;
        q->scripts[i] = 0;
    }

    // SRC: $C0:B65F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* Second placement at $C1:FE9A, distinct from saved return coordinates.
     * Only project A/X and direction; no sprite publication yet. */
    const uint8_t ebb = game == EB_GAME_EBBR;
    intro->x = ebb ? 0x1f8c : 0x0840;
    intro->y = ebb ? 0x0d69 : 0x06e8;
    intro->direction = ebb ? 4 : 2;

    // SRC: $C4:6881 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
    // SRC: $C4:6594 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
    /* A=$FF hits BEQ. Cold actor word $00C0, zero followers. */
    intro->actor_flags = 0x00c0 | 0xc000;
    eb_queue_event(q, 8, ebb ? 0xf3ffa6 : 0xc5e70b);
    intro->foreground = ebb ? 0xf3febe : 0xc7de2b;
    for (uint16_t i = 0; i < sizeof(intro->flags); ++i)
        intro->flags[i] = 0;
    intro->phase = EB_INTRO_READY;
    intro->caller = intro->resume = intro->scene_text = 0;
    intro->bg_a = intro->bg_b = intro->scroll = intro->scroll_y = 0;
    intro->intro_mode = 0;
    intro->text_rate = intro->text_index = intro->text_delay = 0;
    if (ebb)
        return 1; /* $C1:FEBC dispatches before text-speed setup. */

    // SRC: $C2:165E | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
    /* A=11, X=1. One-based flag, SEP limits ORA and STA to a byte. */
    eb_intro_set_flag(intro, 11, 1);
    intro->intro_mode = 1;
    // SRC: $C1:FEC9 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
    /* $C3:FB1F arithmetic progression. CMP #3 uses Z; shifts on
     * IDs 1 and 2 never carry. No N/V outputs cross the boundary. */
    intro->text_index = (uint16_t)(speed-1);
    intro->text_rate = 0x12000u - intro->text_index * 0x800u;
    intro->text_delay = speed == 3 ? 0 : 30*speed;
    return 1;
}

// SRC: $C1:86B1 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
uint32_t eb_intro_start(eb_intro_t *intro)
{
    if (!intro || intro->phase != EB_INTRO_READY)
        return 0;
    /* Specialize the foreground script paths. $C1:86B1 REP #$31 widens
     * both registers (nested EBBR call enters with X=8, outer X=16). */
    if (intro->foreground == 0xf3febe) {
        // SRC: $C1:86B1 | ENTRY M=16 X=8 | DBR=$7E PBR=$C1
        // SRC: $C4:9D6A | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
        /* 08 calls $F3:FED0; 1F 41 02 takes the event-2 equality branch
         * at $C1:BEFE. $C4:9D6A A=1 selects the nonzero background pair.
         * Preserve continuations after the call and the scene command. */
        intro->caller = 0xf3fec3;
        intro->resume = 0xf3fed3;
        intro->bg_a = 0x122;
        intro->bg_b = 0x121;
        intro->phase = EB_INTRO_SCENE_LOAD;
        return 1;
    }
    if (intro->foreground != 0xc7de2b)
        return 0;
    // SRC: $C2:165E | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
    /* 05 7F 01: X=0 selects EOR/AND, SEP restricts STA to a byte.
     * 02 returns to $C1:FF2A without consuming the queued event. */
    eb_intro_set_flag(intro, 383, 0);
    intro->phase = EB_INTRO_WORLD_LOAD;
    return 1;
}

uint32_t eb_intro_loaded(eb_intro_t *intro)
{
    if (!intro)
        return 0;
    if (intro->phase == EB_INTRO_SCENE_LOAD) {
        /* $C4:9DC9..9DF3: variant 1, command 09 starts a 32px scroll. */
        intro->scene_text = 0xf8ad65;
        intro->phase = EB_INTRO_SCROLL;
        return 1;
    }

    /* EBBR only: the last 09 has scrolled out; the time caption and
     * world load have completed. Project the kind-8 handoff, not the
     * intervening script effects or the $F3:FFA6 flag program. */
    if (intro->phase == EB_INTRO_TEXT && intro->foreground == 0xf3febe &&
        intro->scroll_y == 30*32 && !intro->scroll) {
        if (!eb_queue_take(&intro->queue, 8, 0xf3ffa6))
            return 0;
        intro->resume = 0xf3ffa6;
        intro->phase = EB_INTRO_FADE;
        return 1;
    }

    // SRC: $C0:75DD | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* EBGSB cold map only. $C5:EA35 tests flag 18; do not skip its
     * alternate branch on a populated map. $C0:75DD consumes one kind
     * 8 event through eb_queue_take; keep the consumed slot for the
     * continuation below. */
    eb_event_queue_t *q = &intro->queue;
    if (intro->phase != EB_INTRO_WORLD_LOAD || (intro->flags[2] & 2))
        return 0;
    const uint16_t slot = q->read;
    if (!eb_queue_take(q, 8, 0xc5e70b))
        return 0;
    /* $C5:E70B: 04 D5 01, 04 0B 00. Stop before 1F EB FF 06. */
    eb_intro_set_flag(intro, 469, 1);
    eb_intro_set_flag(intro, 11, 1);
    intro->resume = q->scripts[slot]+6;
    intro->phase = EB_INTRO_FADE;
    return 1;
}

// SRC: $C4:9D1E | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
uint32_t eb_intro_scroll(eb_intro_t *intro)
{
    if (!intro || intro->phase != EB_INTRO_SCROLL)
        return 0;
    /* $C4:9D1E..9D69: CLC/ADC #$40 in 8.8 fixed point. CMP high
     * bytes sets Z until a pixel boundary. $C4:9E16 uses unsigned
     * CPX/BCC. No signed overflow or carry escapes the 32px segment. */
    uint16_t old = intro->scroll;
    intro->scroll += 0x40;
    if ((old ^ intro->scroll) & 0xff00)
        ++intro->scroll_y;
    if (intro->scroll >= 0x2000) {
        intro->scroll -= 0x2000;
        intro->phase = EB_INTRO_TEXT;
    }
    return 1;
}
