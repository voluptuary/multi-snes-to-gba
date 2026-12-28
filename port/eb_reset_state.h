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

#endif
