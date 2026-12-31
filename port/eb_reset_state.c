#include "eb_reset_state.h"

#ifdef EB_COMPILED_FIELD
#include "eb_reset_aot.h"
#else
// SRC: $C0:8000 | ENTRY M=8 X=8 | DBR=$00 PBR=$C0
/* Data projection only. $801D is an 8-bit store in the low RAM mirror.
 * REP #$30 at $810A and MVN at $810F precede the 16-bit stores in DBR
 * $7E. Final LDA sets N=1,Z=0; C,V unchanged. No video or stack setup. */
void eb_reset_seed(eb_reset_state_t *state)
{
    state->display_shadow = 0x80;
    state->field_a1 = state->field_a3 = 0x2000;
    state->field_2402 = 0xffff;
    state->seed_lo = 0x1234;
    state->seed_hi = 0x5678;
    state->mode = 1;
    state->callback_selector = 0x851b;

    // SRC: $C0:8B19 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* SEP/LDA/STA/REP: only the low byte is cleared. At the nested call
     * A=$8500, N=0,Z=1; C,V unchanged. No CPU flags stored in game data. */
    state->field_09 = 0;
}
#endif

// SRC: $C0:88B1 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
void eb_sprite_lists_reset(eb_sprite_lists_t *sprites, uint16_t mode)
{
    /* SEP #$20 / REP #$10: byte A, word X. DEX/BEQ tests all 16
     * bits. Both branches restore D and M before RTL, leaving X=16.
     * PLD sets N/Z from saved D ($1F00 on reset); C/V unchanged. */
    for (uint16_t i = 0; i < 4; ++i)
        sprites->queued_bytes[i] = 0;
    const uint16_t list = mode == 1 ? 0 : 1;
    sprites->low_cursor = list ? 0x0800 : 0x0500;
    sprites->high_cursor = sprites->high_base = sprites->low_cursor + 0x0200;
    sprites->remaining = 128;

    /* Two direct pages, 64 byte stores per page. Preserve X, tile,
     * attributes and the other list. $E0 is a source Y, not a GBA Y. */
    for (uint16_t i = 0; i < 128; ++i)
        sprites->lists[list][i].y = 0xe0;
}

// SRC: $C0:8B19 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
void eb_reset_prepare(eb_reset_state_t *state, eb_sprite_lists_t *sprites)
{
    eb_reset_seed(state);
    eb_sprite_lists_reset(sprites, state->mode);

    // SRC: $C0:8B8E | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* Cold only: no queued bytes, special selector $FFFF. PHP/PLP
     * brackets four empty loops. DBR != $FF, remaining == $80 so the
     * caller skips the trap and shifts. $0007 selects list 0, byte 0. */
    sprites->high[0][0] = sprites->remaining;
    for (uint16_t i = 0; i < 8; ++i)
        sprites->saved_scroll[i][0] = sprites->scroll[i];

    /* ASL of mode-1 clears C. SEP #$20 limits EOR to the low byte;
     * REP #$30 returns 16/16 with Z=N=0, V unchanged. */
    sprites->published = (uint8_t)state->mode;
    state->mode ^= 3;
}
