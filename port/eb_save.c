#include "eb_save.h"

// SRC: $EF:0B9E | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
volatile uint8_t *eb_save_begin(volatile uint8_t *base, uint32_t game)
{
    if (!base || game > EB_GAME_EBGSB)
        return 0;
    volatile uint8_t *save = base + game * EB_SAVE_BYTES;
    const uint16_t marker = game == EB_GAME_EBBR ? 0x0530 : 0x0493;
    const uint16_t low = save[EB_SAVE_BYTES - 2];
    const uint16_t high = save[EB_SAVE_BYTES - 1];
    /* CMP/BEQ consumes Z. $EF:0683 resets carry before arithmetic;
     * the marker must remain uncommitted until validation finishes. */
    if ((low | (high << 8)) != marker) {
        // SRC: $C0:8F15 | ENTRY M=8 X=16 | DBR=$7E PBR=$C0
        /* X=$2000, A low=0. DEY sets N on underflow, Z on index 0
         * (still written). C/V unchanged; REP #$30 returns 16/16. */
        for (uint16_t end = EB_SAVE_BYTES; end != 0;)
            save[--end] = 0;
    }
    return save;
}

// SRC: $EF:0630 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
const volatile uint8_t *eb_save_record(const volatile uint8_t *base,
                                       uint32_t game, uint32_t index)
{
    if (!base || game > EB_GAME_EBGSB || index >= 6)
        return 0;
    const uint16_t stride = game == EB_GAME_EBBR ? 0x0550 : 0x0500;
    // SRC: $C0:9032 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* The caller consumes only the low product, clears carry and adds
     * the partition start. Six records fit before the final marker.
     * This is not a general substitute for the multiply scratch state. */
    const uint16_t offset = (uint16_t)(index * stride);
    return base + game * EB_SAVE_BYTES + offset;
}
