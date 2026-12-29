#include <assert.h>
#include <string.h>
#include "eb_file_menu.h"
#include "eb_intro.h"

/* Set one blank record's unique occupied byte and checksum words.
 * EBBR places the byte at record offset $4A (an even payload offset,
 * so the XOR word at +$1E equals the byte); EBGSB places it at $51
 * (an odd payload offset, so the XOR word is the byte shifted by 8).
 * The little-endian sum word at +$1C equals the byte for both. */
static void mark_occupied_record(uint8_t *record, uint32_t game, uint32_t slot)
{
    const uint32_t offset = (game == EB_GAME_EBBR) ? 0x4Au : 0x51u;
    const uint8_t value = (uint8_t)(slot + 1u);
    record[offset] = value;
    record[0x1c] = value;
    record[0x1d] = 0;
    if (game == EB_GAME_EBBR) {
        record[0x1e] = value;
        record[0x1f] = 0;
    } else {
        record[0x1e] = 0;
        record[0x1f] = value;
    }
}

/* Fill a slot's two physical records with blank records: the 20-byte
 * patch prefix intact, everything else zero. */
static void blank_records(uint8_t *pair, const uint8_t *prefix, uint32_t stride)
{
    for (uint32_t copy = 0; copy < 2; ++copy)
        for (uint32_t i = 0; i < stride; ++i) {
            uint8_t value = (i < EB_PREFIX_BYTES) ? prefix[i] : 0;
            pair[copy * stride + i] = value;
        }
}

/* Fill every byte, including padding and unrelated fields, so an
 * accidental write outside the selected flag bit is observable. */
static void pattern_intro(eb_intro_t *intro)
{
    memset(intro, 0x5a, sizeof *intro);
    for (uint32_t i = 0; i < sizeof intro->flags; ++i)
        intro->flags[i] = (uint8_t)(0x81u + i * 37u);
}

/* Exercise every one-based event flag on patterned bytes. Full-struct
 * comparison after each call also covers both neighboring flag bytes. */
static void check_intro_flag_writes(void)
{
    eb_intro_t intro, expected;
    const uint32_t count = (uint32_t)(sizeof intro.flags * 8u);
    for (uint32_t id = 1; id <= count; ++id) {
        const uint32_t index = id - 1u;
        const uint32_t byte = index >> 3;
        const uint8_t mask = (uint8_t)(1u << (index & 7u));
        pattern_intro(&intro);
        intro.flags[byte] |= mask; /* clear must observe a set bit */
        expected = intro;
        expected.flags[byte] &= (uint8_t)~mask;
        assert(eb_intro_set_flag(&intro, (uint16_t)id, 0) == 1);
        assert(!memcmp(&intro, &expected, sizeof intro));
        assert(eb_intro_set_flag(&intro, (uint16_t)id, 0) == 1);
        assert(!memcmp(&intro, &expected, sizeof intro));
        expected.flags[byte] |= mask;
        assert(eb_intro_set_flag(&intro, (uint16_t)id, 1) == 1);
        assert(!memcmp(&intro, &expected, sizeof intro));
        assert(eb_intro_set_flag(&intro, (uint16_t)id, 1) == 1);
        assert(!memcmp(&intro, &expected, sizeof intro));
        expected.flags[byte] &= (uint8_t)~mask;
        assert(eb_intro_set_flag(&intro, (uint16_t)id, 0) == 1);
        assert(!memcmp(&intro, &expected, sizeof intro));
        expected.flags[byte] |= mask;
        /* $0100 is nonzero even though its low byte is zero. */
        assert(eb_intro_set_flag(&intro, (uint16_t)id, 0x0100) == 1);
        assert(!memcmp(&intro, &expected, sizeof intro));
    }
    /* Clearing the last set bit still reports success. */
    pattern_intro(&intro);
    const uint16_t zero_id = 17; /* byte 2, bit 0 */
    const uint32_t zero_byte = (uint32_t)(zero_id - 1u) >> 3;
    const uint8_t zero_mask = (uint8_t)(1u << ((zero_id - 1u) & 7u));
    intro.flags[zero_byte] = zero_mask;
    expected = intro;
    expected.flags[zero_byte] = 0;
    assert(eb_intro_set_flag(&intro, zero_id, 0) == 1);
    assert(!memcmp(&intro, &expected, sizeof intro));
    assert(intro.flags[zero_byte] == 0);
}

/* Native bounds guard rejects invalid IDs without touching the struct. */
static void check_intro_flag_guards(void)
{
    eb_intro_t intro, saved;
    pattern_intro(&intro);
    saved = intro;
    assert(eb_intro_set_flag(NULL, 1, 1) == 0);
    assert(eb_intro_set_flag(NULL, 0, 0) == 0);
    assert(eb_intro_set_flag(&intro, 0, 1) == 0);
    assert(eb_intro_set_flag(&intro, 0, 0) == 0);
    assert(eb_intro_set_flag(&intro, 473, 1) == 0);
    assert(eb_intro_set_flag(&intro, 473, 0) == 0);
    assert(eb_intro_set_flag(&intro, 0xffff, 1) == 0);
    assert(eb_intro_set_flag(&intro, 0xffff, 0) == 0);
    assert(!memcmp(&intro, &saved, sizeof intro));
}

/* Flag 18 selects EBGSB's alternate map branch; rejection must leave
 * the complete prepared state untouched. */
static void check_intro_alternate_map(void)
{
    eb_intro_t intro, expected;
    memset(&intro, 0, sizeof intro);
    assert(eb_intro_prepare(&intro, EB_GAME_EBGSB, 2) == 1);
    assert(eb_intro_start(&intro) == 1);
    assert(eb_intro_set_flag(&intro, 18, 1) == 1);
    expected = intro;
    assert(!eb_intro_loaded(&intro));
    assert(!memcmp(&intro, &expected, sizeof intro));

    /* Clearing the alternate-map flag lets the same state consume the
     * queued cold-map event; updates below are written independently. */
    assert(eb_intro_set_flag(&intro, 18, 0) == 1);
    expected = intro;
    expected.queue.pending = 0;
    expected.queue.current = expected.queue.kinds[0];
    expected.queue.read = 1;
    expected.flags[58] |= 0x10; /* flag 469 */
    expected.flags[1] |= 0x04; /* flag 11 */
    expected.resume = expected.queue.scripts[0] + 6;
    expected.phase = EB_INTRO_FADE;
    assert(eb_intro_loaded(&intro) == 1);
    assert(!memcmp(&intro, &expected, sizeof intro));
}

/* Synthetic SRAM only: check the linked host HAL, not patch fidelity. */
int main(void)
{
    uint8_t cart[2 * EB_SAVE_BYTES], before[sizeof cart], prefix[EB_PREFIX_BYTES];
    eb_slot_image_t scratch;
    eb_file_menu_t menu;
    memset(cart, 0xff, sizeof cart);
    for (uint32_t game = 0; game < 2; ++game) {
        memset(prefix, game + 1, sizeof prefix);
        memcpy(before, cart, sizeof cart);
        assert(eb_save_startup(cart, game, prefix, &scratch) != EB_REPAIR_ERROR);
        const uint32_t other = (1 - game) * EB_SAVE_BYTES;
        assert(!memcmp(cart + other, before + other, EB_SAVE_BYTES));
        memcpy(before, cart, sizeof cart);
        assert(eb_save_startup(cart, game, prefix, &scratch) == 0);
        assert(eb_menu_open(&menu, cart, game, prefix) == EB_MENU_STAY);
        assert(menu.empty_mask == 7);
        for (uint32_t slot = 0; slot < EB_SAVE_SLOTS; ++slot) {
            if (slot)
                assert(eb_menu_keys(&menu, 128) == EB_MENU_STAY); /* Down */
            assert(eb_menu_keys(&menu, 1) == EB_MENU_NEW);
            assert(menu.selected == slot);
        }
        assert(!memcmp(cart, before, sizeof cart));
        /* Reboot with either physical payload damaged, then both. */
        const uint32_t stride = game == EB_GAME_EBBR ? 0x550 : 0x500;
        for (uint32_t slot = 0; slot < EB_SAVE_SLOTS; ++slot) {
            uint8_t *pair = cart + game * EB_SAVE_BYTES + 2 * slot * stride;
            for (uint32_t mask = 1; mask <= 3; ++mask) {
                if (mask & 1) pair[0x20] ^= 1;
                if (mask & 2) pair[stride + 0x20] ^= 1;
                memset(&scratch, 0xa5, sizeof scratch);
                assert(eb_save_startup(cart, game, prefix, &scratch) ==
                       (mask == 3 ? 1u << slot : 0u));
                assert(!memcmp(cart, before, sizeof cart));
            }
        }
    }
    /* Compare staging with the independent physical-pair reader. */
    for (uint32_t game = 0; game < 2; ++game) {
        const uint32_t stride = game == EB_GAME_EBBR ? 0x550 : 0x500;
        memset(prefix, game + 1, sizeof prefix);
        for (uint32_t slot = 0; slot < EB_SAVE_SLOTS; ++slot) {
            uint8_t *pair = cart + game * EB_SAVE_BYTES + 2 * slot * stride;
            /* Reject either damaged half without writing, then restore both
             * physical records without touching any neighboring bytes. */
            memcpy(before, cart, sizeof cart);
            assert(eb_slot_load(cart, game, slot, &scratch));
            for (uint32_t copy = 0; copy < 2; ++copy) {
                scratch.records[copy][0x20] ^= 1;
                assert(!eb_slot_store(cart, game, slot, &scratch));
                assert(!memcmp(cart, before, sizeof cart));
                scratch.records[copy][0x20] ^= 1;
            }
            memset(pair, 0xa5, 2 * stride);
            assert(eb_slot_store(cart, game, slot, &scratch));
            assert(!memcmp(cart, before, sizeof cart));
            memset(pair, 0xa5, 2 * stride);
            assert(eb_slot_erase(cart, game, slot, prefix));
            assert(!memcmp(cart, before, sizeof cart));
            for (uint32_t i = 0; i < 2 * stride; ++i)
                pair[i] = (uint8_t)(i + i / 256 + 13 * slot + 73 * game);
            memcpy(before, cart, sizeof cart);
            assert(eb_slot_load(cart, game, slot, &scratch));
            const uint8_t *body = scratch.records[0] + 0x20;
            eb_load_slot_t load;
            memset(&load, 0xa5, sizeof load);
            assert(eb_load_slot(cart, game, slot, &load));
            assert(!memcmp(load.first, body, sizeof load.first));
            assert(!memcmp(load.second, body + 0x1d9, sizeof load.second));
            assert(!memcmp(load.third, body + 0x493, stride - 0x4b3));
            for (uint32_t i = stride - 0x4b3; i < sizeof load.third; ++i)
                assert(load.third[i] == 0xa5);
            assert(load.pointer[0] == (body[0x1d4] | body[0x1d5] << 8));
            assert(load.pointer[1] == (body[0x1d6] | body[0x1d7] << 8));
            assert(!memcmp(cart, before, sizeof cart));
        }
    }
    /* Occupied-to-empty copy fixture: slot 1 is blank, slots 0 and 2 are
     * occupied. Rejections must not write; the valid copy changes only the
     * destination pair and keeps the other title's partition intact. */
    for (uint32_t game = 0; game < 2; ++game) {
        const uint32_t stride = game == EB_GAME_EBBR ? 0x550 : 0x500;
        const uint32_t occupied = 0x20 + (game == EB_GAME_EBBR ? 0x2a : 0x31);
        memset(prefix, game + 1, sizeof prefix);
        memset(cart, 0, sizeof cart);
        assert(eb_save_startup(cart, game, prefix, &scratch) == 0);
        uint8_t *save = cart + game * EB_SAVE_BYTES;
        uint8_t *slot0 = save;
        uint8_t *slot1 = save + 2 * stride;
        uint8_t *slot2 = save + 4 * stride;
        assert(eb_save_record(cart, game, 2) == slot1);
        for (uint32_t i = 0; i < 2 * stride; ++i) {
            slot0[i] = (uint8_t)(i * 7 + 11);
            slot2[i] = (uint8_t)(i * 5 + 29);
        }
        for (uint32_t copy = 0; copy < 2; ++copy) {
            memcpy(slot0 + copy * stride, prefix, EB_PREFIX_BYTES);
            memcpy(slot2 + copy * stride, prefix, EB_PREFIX_BYTES);
        }
        slot0[occupied] = 1;
        slot2[occupied] = 2;
        memcpy(before, cart, sizeof cart);

        assert(!eb_slot_copy(cart, game, 0, 0)); /* same slot */
        assert(!eb_slot_copy(cart, game, 0, 2)); /* destination occupied */
        assert(!eb_slot_copy(cart, game, 1, 0)); /* source empty */
        assert(!eb_slot_copy(cart, game, 1, 1)); /* empty and same */
        assert(!eb_slot_copy(cart, game, 0, EB_SAVE_SLOTS));
        assert(!eb_slot_copy(cart, game, EB_SAVE_SLOTS, 1));
        assert(!memcmp(cart, before, sizeof cart));

        assert(eb_slot_copy(cart, game, 0, 1));
        assert(!memcmp(slot1, slot0, 2 * stride));
        assert(!memcmp(cart, before, (size_t)(slot1 - cart)));
        assert(!memcmp(slot2, before + (slot2 - cart), 2 * stride));
        assert(!memcmp(cart + (1 - game) * EB_SAVE_BYTES,
                       before + (1 - game) * EB_SAVE_BYTES, EB_SAVE_BYTES));
        eb_file_row_t source_row, destination_row;
        assert(eb_file_row(cart, game, 0, &source_row));
        assert(eb_file_row(cart, game, 1, &destination_row));
        assert(source_row.occupied && destination_row.occupied);
        assert(source_row.row_parameter == destination_row.row_parameter);
        assert(!memcmp(source_row.name, destination_row.name, sizeof source_row.name));

        /* The copied slot becomes a valid empty destination after erase. */
        memcpy(before, cart, sizeof cart);
        assert(eb_slot_erase(cart, game, 1, prefix));
        assert(eb_file_row(cart, game, 1, &destination_row));
        assert(!destination_row.occupied);
        assert(eb_slot_copy(cart, game, 2, 1));
        assert(!memcmp(slot1, slot2, 2 * stride));
        assert(!memcmp(slot0, before + (slot0 - cart), 2 * stride));
        assert(!memcmp(cart + (1 - game) * EB_SAVE_BYTES,
                       before + (1 - game) * EB_SAVE_BYTES, EB_SAVE_BYTES));
    }
    /* Occupied-record recovery fixture: initialize both 8 KiB
     * partitions, fill all three slots of each title with identical
     * primary/backup copies, then damage one or both copies of a slot
     * against a full 16 KiB snapshot. */
    memset(cart, 0, sizeof cart);
    for (uint32_t game = 0; game < 2; ++game) {
        memset(prefix, game + 1, sizeof prefix);
        assert(eb_save_startup(cart, game, prefix, &scratch) == 0);
    }
    for (uint32_t game = 0; game < 2; ++game) {
        const uint32_t stride = (game == EB_GAME_EBBR) ? 0x550u : 0x500u;
        for (uint32_t slot = 0; slot < EB_SAVE_SLOTS; ++slot) {
            uint8_t *first = cart + game * EB_SAVE_BYTES + 2 * slot * stride;
            uint8_t *second = first + stride;
            for (uint32_t copy = 0; copy < 2; ++copy) {
                uint8_t *record = (copy == 0) ? first : second;
                mark_occupied_record(record, game, slot);
            }
            assert(!memcmp(first, second, stride));
        }
    }
    for (uint32_t game = 0; game < 2; ++game) {
        for (uint32_t slot = 0; slot < EB_SAVE_SLOTS; ++slot) {
            eb_slot_image_t image;
            assert(eb_slot_load(cart, game, slot, &image));
            assert(eb_slot_payload_mask(&image, game) == 3u);
            eb_file_row_t row;
            assert(eb_file_row(cart, game, slot, &row));
            assert(row.occupied);
        }
    }
    for (uint32_t game = 0; game < 2; ++game) {
        memset(prefix, game + 1, sizeof prefix);
        memcpy(before, cart, sizeof cart);
        assert(eb_save_startup(cart, game, prefix, &scratch) == 0);
        assert(!memcmp(cart, before, sizeof cart));
    }
    uint8_t snap[sizeof cart];
    memcpy(snap, cart, sizeof cart);
    for (uint32_t game = 0; game < 2; ++game) {
        memset(prefix, game + 1, sizeof prefix);
        const uint32_t stride = (game == EB_GAME_EBBR) ? 0x550u : 0x500u;
        for (uint32_t slot = 0; slot < EB_SAVE_SLOTS; ++slot) {
            uint8_t *pair = cart + game * EB_SAVE_BYTES + 2 * slot * stride;
            for (uint32_t damage = 0; damage < 3; ++damage) {
                memcpy(cart, snap, sizeof cart);
                /* Case 0 damages the primary copy, case 1 the backup,
                 * case 2 both. */
                if (damage != 1)
                    pair[0x20] ^= 1;
                if (damage != 0)
                    pair[stride + 0x20] ^= 1;
                memset(&scratch, 0xa5, sizeof scratch);
                const uint32_t result =
                    eb_save_startup(cart, game, prefix, &scratch);
                if (damage < 2) {
                    assert(result == 0);
                    assert(!memcmp(cart, snap, sizeof cart));
                } else {
                    assert(result == (1u << slot));
                    uint8_t expected[sizeof cart];
                    memcpy(expected, snap, sizeof cart);
                    blank_records(expected + (size_t)(pair - cart), prefix, stride);
                    assert(!memcmp(cart, expected, sizeof cart));
                }
                for (uint32_t g = 0; g < 2; ++g) {
                    for (uint32_t s = 0; s < EB_SAVE_SLOTS; ++s) {
                        eb_file_row_t row;
                        assert(eb_file_row(cart, g, s, &row));
                        assert(row.occupied ==
                               (damage < 2 || g != game || s != slot));
                    }
                }
            }
        }
    }
    check_intro_flag_writes();
    check_intro_flag_guards();
    check_intro_alternate_map();
    assert(eb_walk_x(0xffff0000u, 2) == 0x6000);
    assert(eb_walk_y(0x6000, 0) == 0xffff0000u);
    assert(eb_walk_x(0, 3) == 63718 && eb_walk_y(0, 3) == 63718);
    assert(eb_walk_x(42, 8) == 42 && eb_walk_y(42, 0xffff) == 42);
    return 0;
}
