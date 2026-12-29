#include <assert.h>
#include <string.h>
#include "eb_file_menu.h"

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
    return 0;
}
