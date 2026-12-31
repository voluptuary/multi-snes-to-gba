#ifndef EB_INTRO_H
#define EB_INTRO_H

#include <stdint.h>

/* Script IDs are patch addresses for build-time identification, never
 * CPU entry points or runtime pointers into a SNES image. */
typedef struct {
    uint32_t scripts[4];
    uint16_t kinds[4];
    uint16_t read, write, current, pending;
} eb_event_queue_t;

/* Project the five door gates, interaction latch and contacts 24..29.
 * M16/X16, DBR=$7E, PBR=$C0. No CPU register outputs escape to gameplay. */
typedef struct {
    uint16_t enabled, mode, lock_a, lock_b, active, contacts_enabled;
    uint16_t contacts[6];
} eb_door_state_t;

/* Opening-only projection of flags 517 (house) and 828 (lamp).
 * Not part of the file-menu ABI or a gameplay save record. */
typedef struct {
    eb_door_state_t door;
    uint16_t lights_on, lamp_started;
} eb_opening_events_t;

#ifdef EB_COMPILED_FIELD
typedef struct {
    uint32_t script;
    uint16_t offset, gate, x, y;
    uint8_t facing, style;
} eb_door_record_t;

uint16_t eb_door_find(uint16_t game, uint16_t offset, eb_door_record_t *out);
uint16_t eb_door_allowed(const eb_door_record_t *door, const uint8_t *flags, uint16_t bytes);
uint16_t eb_field_direction(uint16_t keys, uint16_t pending);
void eb_interact_door(eb_event_queue_t *queue, eb_door_state_t *state, uint16_t offset);
void eb_opening_control(eb_event_queue_t *queue, eb_opening_events_t *events);
uint32_t eb_door_step(eb_event_queue_t *queue, eb_opening_events_t *events,
                      uint16_t offset, uint16_t elapsed);
#endif

typedef struct {
    eb_event_queue_t queue;
    uint32_t foreground, text_rate;
    uint16_t x, y, direction, actor_flags, text_index, text_delay;
    uint16_t intro_mode;
    uint8_t flags[59]; /* Cold flag prefix through event $01D5. */
    uint8_t phase;
    uint32_t caller, resume, scene_text;
    uint16_t bg_a, bg_b, scroll, scroll_y;
} eb_intro_t;

enum {
    EB_INTRO_READY, EB_INTRO_SCENE_LOAD, EB_INTRO_SCROLL, EB_INTRO_TEXT,
    EB_INTRO_WORLD_LOAD, EB_INTRO_FADE, EB_INTRO_LAMP, EB_INTRO_BATTLE_PENDING
};

void eb_queue_event(eb_event_queue_t *queue, uint16_t kind, uint32_t script);
void eb_queue_filter(eb_event_queue_t *queue);
/* $C0:75DD cold-map dequeue, native status return. Consumes the
 * head event if kind and full 32-bit script match; native guards reject
 * null, read>=4, read==write and mismatches without writes. Success
 * clears pending, sets current=kinds[read] and read=(read+1)&3; slots
 * and write are never modified and pending is not tested. */
uint32_t eb_queue_take(eb_event_queue_t *queue, uint16_t kind, uint32_t script);
/* Both initial rooms, dry floor, normal walking only. Direction 0=N, clockwise.
 * These return candidate 16.16 positions, not collision-approved moves. */
uint32_t eb_walk_x(uint32_t x, uint16_t direction);
uint32_t eb_walk_y(uint32_t y, uint16_t direction);
/* Loaded 64x64 collision ring, integer candidate coordinates. Updates
 * direction for slides and returns surface flags (0xc0 blocks motion).
 * Bedroom only: no ladder, stairs or NPC side effects. */
uint16_t eb_walk_collision(const uint8_t *ring, uint16_t x, uint16_t y,
                           uint16_t *direction);
typedef struct {
    uint32_t x, y;
} eb_walk_position_t;
/* Active-high GBA D-pad. Opposing directions and idle return 0xffff. */
uint16_t eb_walk_direction(uint16_t keys);
uint16_t eb_walk_step(eb_walk_position_t *pos, const uint8_t *ring, uint16_t dir);
/* Returns 2 on a matching type-2 door, without committing the step. */
uint16_t eb_walk_to_door(eb_walk_position_t *pos, const uint8_t *ring, uint16_t dir,
                         const uint16_t *door);
extern const uint16_t ebbr_objects[], ebgsb_objects[];
uint16_t eb_field_surface(const uint8_t *ring, uint16_t column, uint16_t row,
                          uint16_t *object);
uint32_t eb_map_object(const uint16_t *map, uint16_t column, uint16_t row);
#define EB_DOOR_RECORD(offset) (0x20000u | (offset))
uint32_t eb_walk_field(eb_walk_position_t *pos, const uint8_t *ring, uint16_t dir,
                       const uint16_t *map);
/* EBBR first encounter only. 16.16 world coordinates and 8.8 velocity.
 * The two patch-derived vector tables overlap by sixteen words. */
typedef struct {
    eb_walk_position_t pos;
    uint16_t tick, center_x, center_y;
    int16_t rise;
} eb_lamp_t;
void eb_lamp_start(eb_lamp_t *lamp);
/* Returns zero once the pursuit reaches the 16-pixel contact box. */
uint16_t eb_lamp_step(eb_lamp_t *lamp, const eb_walk_position_t *leader,
                      const uint16_t vectors[112], const uint16_t slopes[16]);
/* $C2:165E event flag write. IDs are one-based over flags[59] (1..472):
 * value 0 clears the bit and any nonzero 16-bit value sets it ($0100 sets).
 * Returns 1 after writing, even when the byte becomes zero; returns 0 for a
 * null intro or an ID outside 1..sizeof(flags)*8. The bounds guard is native. */
uint32_t eb_intro_set_flag(eb_intro_t *intro, uint16_t id, uint16_t value);
/* New game only. Stops before interpreting the first foreground script. */
uint32_t eb_intro_prepare(eb_intro_t *intro, uint32_t game, uint32_t speed);
uint32_t eb_intro_start(eb_intro_t *intro);
/* Explicit load completion barrier. Do not run until the scene is ready. */
uint32_t eb_intro_loaded(eb_intro_t *intro);
uint32_t eb_intro_scroll(eb_intro_t *intro);

#endif
