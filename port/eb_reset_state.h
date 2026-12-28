#ifndef EB_RESET_STATE_H
#define EB_RESET_STATE_H

#include <stdint.h>

/* Native fields, not a packed WRAM overlay. Keep the callback selector
 * as data; it is not a callable ARM address. */
typedef struct {
    uint16_t callback_selector;  /* $0020 */
    uint16_t seed_lo, seed_hi;   /* $0024, $0026 */
    uint16_t mode;               /* $002E */
    uint16_t field_a1, field_a3; /* $00A1, $00A3: unaligned in the source */
    uint16_t field_2402;
    uint8_t field_09;
    uint8_t display_shadow;      /* $000D */
} eb_reset_state_t;

void eb_reset_seed(eb_reset_state_t *state);

/* Game-side sprite lists, not GBA OBJ attributes. Source offsets are
 * selectors only; never cast one to a pointer. */
typedef struct {
    uint8_t x, y, tile, attributes;
} eb_sprite_t;

typedef struct {
    uint16_t queued_bytes[4]; /* $2504, $2606, $2708, $280A */
    uint16_t low_cursor, high_cursor, high_base; /* $03, $05, $07 */
    uint8_t remaining; /* $0A */
    eb_sprite_t lists[2][128];
    uint8_t high[2][32]; /* packed size and high X bits */
    uint8_t published; /* $002C */
    uint16_t scroll[8]; /* $0031..$0040 */
    uint16_t saved_scroll[8][2]; /* $0041..$0060, interleaved */
} eb_sprite_lists_t;

void eb_sprite_lists_reset(eb_sprite_lists_t *sprites, uint16_t mode);
/* Cold-start specialization. Caller supplies cleared game storage. */
void eb_reset_prepare(eb_reset_state_t *state, eb_sprite_lists_t *sprites);

#endif
