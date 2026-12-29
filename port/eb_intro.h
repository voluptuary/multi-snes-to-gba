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
    EB_INTRO_WORLD_LOAD, EB_INTRO_FADE
};

void eb_queue_event(eb_event_queue_t *queue, uint16_t kind, uint32_t script);
/* New game only. Stops before interpreting the first foreground script. */
uint32_t eb_intro_prepare(eb_intro_t *intro, uint32_t game, uint32_t speed);
uint32_t eb_intro_start(eb_intro_t *intro);
/* Explicit load completion barrier. Do not run until the scene is ready. */
uint32_t eb_intro_loaded(eb_intro_t *intro);
uint32_t eb_intro_scroll(eb_intro_t *intro);

#endif
