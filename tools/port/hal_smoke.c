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
    }
    return 0;
}
