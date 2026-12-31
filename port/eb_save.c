#include "eb_save.h"

#ifdef EB_COMPILED_FIELD
#include "eb_transfer_aot.h"
#else
static void eb_save_copy_bytes(volatile uint8_t *dst, const volatile uint8_t *src, uint16_t count)
{
    while (count != 0) {
        --count;
        dst[count] = src[count];
    }
}

static void eb_save_fill_bytes(volatile uint8_t *dst, uint16_t value, uint16_t count)
{
    while (count != 0)
        dst[--count] = (uint8_t)value;
}
#endif

static uint16_t record_bytes(uint32_t game)
{
    return game == EB_GAME_EBBR ? 0x0550 : 0x0500;
}

static uint16_t word_at(const uint8_t *p)
{
    return (uint16_t)(p[0] | (p[1] << 8));
}

static uint32_t integrity(const uint8_t *record, uint16_t size)
{
    uint16_t sum = 0, parity = 0;
    /* CLC before each ADC; EOR uses full little-endian words. */
    for (uint16_t i = 0x20; i < size; i += 2) {
        // SRC: $EF:0734 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
        sum = (uint16_t)(sum + record[i] + record[i+1]);
        // SRC: $EF:077B | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
        parity ^= word_at(record + i);
    }
    return sum | ((uint32_t)parity << 16);
}

// SRC: $EF:07C0 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_slot_payload_mask(const eb_slot_image_t *image, uint32_t game)
{
    if (!image || game > EB_GAME_EBGSB)
        return 0;
    uint32_t mask = 0;
    for (uint16_t copy = 0; copy < 2; ++copy) {
        const uint8_t *record = image->records[copy];
        uint32_t check = integrity(record, record_bytes(game));
        /* Both CMPs must produce Z=1 for the source's success return. */
        if ((uint16_t)check == word_at(record + 0x1c) && check >> 16 == word_at(record + 0x1e))
            mask |= 1u << copy;
    }
    return mask;
}

// SRC: $EF:05A9 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
static void blank_record(uint8_t *record, uint16_t size, const uint8_t *prefix)
{
    eb_save_fill_bytes(record, 0, size);
    eb_save_copy_bytes(record, prefix, EB_PREFIX_BYTES);
}

static uint32_t prefix_valid(const uint8_t *prefix)
{
    if (!prefix)
        return 0;
    for (uint16_t i = 0; i < EB_PREFIX_BYTES; ++i)
        if (!prefix[i])
            return 0;
    return 1;
}

// SRC: $EF:0825 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_slot_repair(eb_slot_image_t *image, uint32_t game, const uint8_t *prefix)
{
    if (!image || game > EB_GAME_EBGSB || !prefix_valid(prefix))
        return EB_REPAIR_ERROR;
    const uint16_t size = record_bytes(game);
    uint32_t changed = 0;
    /* $EF:0683 precedes the pair check. A header mismatch produces a
     * blank (zero checksums), not a payload failure. */
    for (uint16_t c = 0; c < 2; ++c) {
        // SRC: $C0:8F2F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
        /* SEP limits CMP to bytes. Stop on first Z=0, REP restores 16/16. */
        for (uint16_t i = 0; i < EB_PREFIX_BYTES; ++i) {
            if (image->records[c][i] != prefix[i]) {
                blank_record(image->records[c], size, prefix);
                changed |= 1u << c;
                break;
            }
        }
    }
    const uint32_t valid = eb_slot_payload_mask(image, game);
    if (valid == 3)
        return changed;
    if (!valid) {
        blank_record(image->records[0], size, prefix);
        blank_record(image->records[1], size, prefix);
        return EB_PAIR_LOST | 3;
    }
    // SRC: $EF:06A2 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
    const uint16_t from = valid == 1 ? 0 : 1;
    const uint16_t to = from ^ 1;
    // SRC: $C0:8EED | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* DEY/BPL copies through byte zero. Final N=1, Z=0; C/V unchanged. */
    eb_save_copy_bytes(image->records[to], image->records[from], size);
    return changed | (1u << to);
}

static uint16_t save_marker(uint32_t game)
{
    return game == EB_GAME_EBBR ? 0x0530 : 0x0493;
}

static uint32_t marker_matches(const volatile uint8_t *save, uint32_t game)
{
    const uint16_t low = save[EB_SAVE_BYTES - 2];
    const uint16_t high = save[EB_SAVE_BYTES - 1];
    return (low | (high << 8)) == save_marker(game);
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
        eb_save_fill_bytes(save, 0, EB_SAVE_BYTES);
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

// SRC: $EF:0A68 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_load_slot(const volatile uint8_t *base, uint32_t game,
                      uint32_t slot, eb_load_slot_t *out)
{
    if (!base || !out || game > EB_GAME_EBGSB || slot >= EB_SAVE_SLOTS)
        return 0;
    /* A carries the slot index and Y=2*stride through $C0:9032, whose
     * low 16-bit product is added to $30:6020 (record payload start).
     * Both patches use the same $1D9 and $2BA copy lengths; the third
     * length is $9D for EBBR ($550-$4B3) or $4D for EBGSB ($500-$4B3).
     * Copies come from the primary record only; the backup is ignored. */
    const uint16_t stride = record_bytes(game);
    const uint32_t offset = game * EB_SAVE_BYTES +
                            (uint32_t)slot * 2u * stride + 0x20u;
    const volatile uint8_t *src = base + offset;
    const uint16_t third = game == EB_GAME_EBBR ? 0x09d : 0x04d;
    eb_save_copy_bytes(out->first, src, EB_LOAD_FIRST);
    eb_save_copy_bytes(out->second, src + EB_LOAD_FIRST, EB_LOAD_SECOND);
    eb_save_copy_bytes(out->third, src + EB_LOAD_FIRST + EB_LOAD_SECOND, third);
    /* $C0:8EED returns with M=X=16 and DBR/PBR unchanged; the final
     * LDA/STA pair mirrors $7E:99C9..99CC to $7E:00A7..00AA. The
     * source leaves A as the high word and does not return a status;
     * this native wrapper returns 1 for success, 0 for invalid args. */
    out->pointer[0] = (uint16_t)(out->first[0x1d4] |
                                 (out->first[0x1d5] << 8));
    out->pointer[1] = (uint16_t)(out->first[0x1d6] |
                                 (out->first[0x1d7] << 8));
    return 1;
}

// SRC: $C1:ED5B | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
uint32_t eb_file_row(const volatile uint8_t *base, uint32_t game,
                     uint32_t slot, eb_file_row_t *out)
{
    if (!out || !slot_ready(base, game, slot))
        return 0;
    /* Read the primary fields from the staged first/third regions. The
     * menu's $EF:0A68 call is the only source of these row bytes.
     * $ED7A AND #$00FF sets Z for a blank row; the neighboring byte is
     * ignored. SEP/REP switches A for byte copies, X stays 16-bit. */
    eb_load_slot_t stage;
    if (!eb_load_slot(base, game, slot, &stage))
        return 0;
    out->occupied = stage.first[game == EB_GAME_EBBR ? 0x2a : 0x31] != 0;
    /* $EDB4..EDCA advances X even for an embedded zero. */
    const uint16_t name = game == EB_GAME_EBBR ? 0x80 : 0x30;
    for (uint16_t i = 0; i < 6; ++i)
        out->name[i] = out->occupied ? stage.third[name+i] : 0;
    out->row_parameter = out->occupied ? (uint16_t)(stage.first[0x1d8] << 8) : 0x0100;
    return 1;
}

// SRC: $EF:0C15 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_slot_copy(volatile uint8_t *base, uint32_t game,
                      uint32_t source, uint32_t destination)
{
    eb_file_row_t row;
    if (source == destination || !eb_file_row(base, game, source, &row) || !row.occupied ||
        !eb_file_row(base, game, destination, &row) || row.occupied)
        return 0;
    /* X=source, A=destination. ASL selects the first record; INX/INC
     * advance to the second. No carry for indices 0..2. $EF:06A2
     * copies each record backward, never crossing the patch stride. */
    const uint16_t size = record_bytes(game);
    volatile uint8_t *save = base + game * EB_SAVE_BYTES;
    for (uint16_t c = 0; c < 2; ++c) {
        const uint16_t src = (2 * source + c) * size;
        const uint16_t dst = (2 * destination + c) * size;
        eb_save_copy_bytes(save + dst, save + src, size);
    }
    return 1;
}

// SRC: $EF:0BFA | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_slot_erase(volatile uint8_t *base, uint32_t game,
                       uint32_t slot, const uint8_t *prefix)
{
    if (!slot_ready(base, game, slot) || !prefix_valid(prefix))
        return 0;
    /* ASL/INC select 2*A and 2*A+1. Both blank calls leave M/X=16;
     * final PLD sets N/Z from the restored D. No CPU status is exported. */
    const uint16_t size = record_bytes(game);
    volatile uint8_t *pair = base + game * EB_SAVE_BYTES + 2 * slot * size;
    for (uint16_t c = 0; c < 2; ++c) {
        volatile uint8_t *record = pair + c * size;
        eb_save_fill_bytes(record, 0, size);
        eb_save_copy_bytes(record, prefix, EB_PREFIX_BYTES);
    }
    return 1;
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

// SRC: $EF:0A4D | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_slot_settings(volatile uint8_t *base, uint32_t game, uint32_t slot,
                          eb_slot_image_t *scratch, const uint8_t settings[3])
{
    if (!settings || settings[0] > 3 || settings[1] > 2 || settings[2] > 5 ||
        !eb_slot_load(base, game, slot, scratch) || eb_slot_payload_mask(scratch, game) != 3)
        return 0;
    // SRC: $EF:088F | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
    /* Setup projection only: no live clock, retry loop or CPU flags exported. */
    for (uint16_t copy = 0; copy < 2; ++copy) {
        uint8_t *record = scratch->records[copy];
        record[EB_SPEED_OFFSET] = settings[0];
        record[EB_SOUND_OFFSET] = settings[1];
        record[EB_WINDOW_OFFSET] = settings[2];
        uint32_t check = integrity(record, record_bytes(game));
        for (uint16_t i = 0; i < 4; ++i)
            record[0x1c+i] = (uint8_t)(check >> (8*i));
    }
    return eb_slot_store(base, game, slot, scratch);
}

// SRC: $EF:0B9E | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
uint32_t eb_save_startup(volatile uint8_t *base, uint32_t game,
                         const uint8_t *prefix, eb_slot_image_t *scratch)
{
    if (!scratch || !prefix_valid(prefix))
        return EB_REPAIR_ERROR;
    volatile uint8_t *save = eb_save_begin(base, game);
    if (!save)
        return EB_REPAIR_ERROR;
    uint32_t lost = 0;
    const uint16_t size = record_bytes(game);
    // SRC: $EF:0683 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
    /* Fuse the six-record scan and three independent pair checks.
     * CPX/BCC uses unsigned counts. Only changed records need writing. */
    for (uint16_t slot = 0; slot < EB_SAVE_SLOTS; ++slot) {
        volatile uint8_t *pair = save + 2 * slot * size;
        for (uint16_t c = 0; c < 2; ++c)
            for (uint16_t i = 0; i < size; ++i)
                scratch->records[c][i] = pair[c * size + i];
        const uint32_t result = eb_slot_repair(scratch, game, prefix);
        if (result == EB_REPAIR_ERROR)
            return EB_REPAIR_ERROR;
        if (result & EB_PAIR_LOST)
            lost |= 1u << slot;
        for (uint16_t c = 0; c < 2; ++c)
            if (result & (1u << c))
                for (uint16_t i = size; i != 0; --i)
                    pair[c * size + i-1] = scratch->records[c][i-1];
    }
    /* $EF:0BF6 is last. Skip an identical marker on a clean start. */
    if (!marker_matches(save, game)) {
        const uint16_t marker = save_marker(game);
        save[EB_SAVE_BYTES-2] = (uint8_t)marker;
        save[EB_SAVE_BYTES-1] = (uint8_t)(marker >> 8);
    }
    return lost;
}
