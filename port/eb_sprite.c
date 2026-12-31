#include "eb_sprite.h"

/* SRC: $C0:8D92 / $C0:8D98, both verified patched images.
 * Two C0 callers are statically traced with M=16/X=16 and A=$0062; PBR=$C0.
 * Runtime watches in both patches observe a reachable A.low=$61 call with
 * DBR=$7E/PBR=$C0. Body: PHP; SEP #$20; STA $000E; STA.l $002101; PLP; RTL.
 * Thus the observed ordered effect is one WRAM byte followed by SNES OBSEL.
 * This adapter describes only OBSEL, not the scratch.
 */
uint32_t eb_sprite_mode_decode(uint8_t select, eb_sprite_mode_t *out)
{
    if (!out) return 0;

    const uint8_t index = (uint8_t)(select & 7u);
    /* Reachable selector 1 is 8x8/32x32; source setup also writes selector 2
     * (8x8/64x64). Both pairs map to GBA square OBJ sizes. Other pairs remain
     * blocked until their source shapes and reachable callers are verified. */
    if (index != 1u && index != 2u) return 0;
    const eb_sprite_mode_t decoded = {
        0, 0, 0, (uint8_t)(index == 1u ? 2u : 3u),
        (uint8_t)((select >> 3) & 3u),
        (uint16_t)(((uint16_t)(select >> 5) & 7u) * 0x2000u)
    };
    *out = decoded;
    return 1;
}

uint32_t eb_sprite_native_configure(eb_sprite_state_t *state, uint8_t select)
{
    if (!state) return 0;
    eb_sprite_mode_t mode;
    if (!eb_sprite_mode_decode(select, &mode)) return 0;

    /* Match the recovered state sequence: low byte first, then mode effect. */
    state->source_obsel = select;
    state->mode.small_shape = mode.small_shape;
    state->mode.small_size = mode.small_size;
    state->mode.large_shape = mode.large_shape;
    state->mode.large_size = mode.large_size;
    state->mode.name_select = mode.name_select;
    state->mode.source_base_word = mode.source_base_word;
    return 1;
}

uint32_t eb_sprite_oam_record(const eb_sprite_mode_t *mode,
                              const eb_sprite_request_t *request,
                              uint16_t out[4])
{
    if (!mode || !request || !out || request->size > 1u ||
        request->x >= 512u || request->y >= 256u)
        return 0;

    const uint16_t shape = request->size ? mode->large_shape : mode->small_shape;
    const uint16_t size_code = request->size ? mode->large_size : mode->small_size;
    const uint16_t attr0 = (uint16_t)((request->y & 0xffu) | (shape << 14));
    const uint16_t attr1 = (uint16_t)((request->x & 0x1ffu) | (size_code << 14));
    out[0] = attr0;
    out[1] = attr1;
    out[2] = request->attr2;
    out[3] = 0;
    return 1;
}
