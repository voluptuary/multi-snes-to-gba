#include "eb_save.h"

static uint16_t record_bytes(uint32_t game)
{
    return game == EB_GAME_EBBR ? 0x0550 : 0x0500;
}

static uint16_t word_at(const uint8_t *p)
{
    return (uint16_t)(p[0] | (p[1] << 8));
}

// SRC: $EF:07C0 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_slot_payload_mask(const eb_slot_image_t *image, uint32_t game)
{
    if (!image || game > EB_GAME_EBGSB)
        return 0;
    uint32_t mask = 0;
    for (uint16_t copy = 0; copy < 2; ++copy) {
        const uint8_t *record = image->records[copy];
        uint16_t sum = 0, parity = 0;
        /* Fuse both passes over stable RAM. CLC before each ADC means
         * the byte sum wraps at 16 bits; EOR uses full little-endian words.
         * CPX-independent loop bounds; no arithmetic flags escape to C. */
        for (uint16_t i = 0x20; i < record_bytes(game); i += 2) {
            // SRC: $EF:0734 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
            sum = (uint16_t)(sum + record[i] + record[i+1]);
            // SRC: $EF:077B | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
            parity ^= word_at(record + i);
        }
        /* Both CMPs must produce Z=1 for the source's success return. */
        if (sum == word_at(record + 0x1c) && parity == word_at(record + 0x1e))
            mask |= 1u << copy;
    }
    return mask;
}

static uint32_t marker_matches(const volatile uint8_t *save, uint32_t game)
{
    const uint16_t marker = game == EB_GAME_EBBR ? 0x0530 : 0x0493;
    const uint16_t low = save[EB_SAVE_BYTES - 2];
    const uint16_t high = save[EB_SAVE_BYTES - 1];
    return (low | (high << 8)) == marker;
}

// SRC: $EF:0B9E | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
volatile uint8_t *eb_save_begin(volatile uint8_t *base, uint32_t game)
{
    if (!base || game > EB_GAME_EBGSB)
        return 0;
    volatile uint8_t *save = base + game * EB_SAVE_BYTES;
    /* CMP/BEQ consumes Z. $EF:0683 resets carry before arithmetic;
     * the marker must remain uncommitted until validation finishes. */
    if (!marker_matches(save, game)) {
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
    if (!base || game > EB_GAME_EBGSB || index >= 2 * EB_SAVE_SLOTS)
        return 0;
    const uint16_t stride = record_bytes(game);
    // SRC: $C0:9032 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* The caller consumes only the low product, clears carry and adds
     * the partition start. Six records fit before the final marker.
     * This is not a general substitute for the multiply scratch state. */
    const uint16_t offset = (uint16_t)(index * stride);
    return base + game * EB_SAVE_BYTES + offset;
}

// SRC: $EF:0825 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
/* ASL of the 16-bit slot selects the first record; the next is adjacent.
 * Restrict the index before doubling. No checksum/repair semantics here. */
static uint32_t slot_ready(const volatile uint8_t *base, uint32_t game, uint32_t slot)
{
    return base && game <= EB_GAME_EBGSB && slot < EB_SAVE_SLOTS &&
           marker_matches(base + game * EB_SAVE_BYTES, game);
}

uint32_t eb_slot_load(const volatile uint8_t *base, uint32_t game,
                      uint32_t slot, eb_slot_image_t *out)
{
    if (!out || !slot_ready(base, game, slot))
        return 0;
    const volatile uint8_t *src = eb_save_record(base, game, 2 * slot);
    const uint16_t size = record_bytes(game);
    for (uint16_t copy = 0; copy < 2; ++copy)
        for (uint16_t i = 0; i < EB_RECORD_MAX; ++i)
            out->records[copy][i] = i < size ? *src++ : 0;
    return 1;
}

uint32_t eb_slot_store(volatile uint8_t *base, uint32_t game,
                       uint32_t slot, const eb_slot_image_t *in)
{
    if (!slot_ready(base, game, slot) || eb_slot_payload_mask(in, game) != 3)
        return 0;
    const uint16_t size = record_bytes(game);
    volatile uint8_t *dst = base + game * EB_SAVE_BYTES + 2 * slot * size;
    for (uint16_t copy = 0; copy < 2; ++copy)
        for (uint16_t i = 0; i < size; ++i)
            *dst++ = in->records[copy][i];
    return 1;
}
