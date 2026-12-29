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
    uint8_t flags[2];
} eb_intro_t;

void eb_queue_event(eb_event_queue_t *queue, uint16_t kind, uint32_t script);
/* New game only. Stops before interpreting the first foreground script. */
uint32_t eb_intro_prepare(eb_intro_t *intro, uint32_t game, uint32_t speed);

#endif
