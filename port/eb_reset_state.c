#include "eb_reset_state.h"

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
