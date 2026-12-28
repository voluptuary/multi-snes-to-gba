#ifndef EB_SAVE_H
#define EB_SAVE_H

#include <stdint.h>

enum { EB_SAVE_BYTES = 8192, EB_GAME_EBBR = 0, EB_GAME_EBGSB = 1 };

/* Base must cover both game partitions. SRAM is byte-wide on GBA.
 * Returns the selected partition for scanning, or NULL on invalid choice.
 * A bad marker clears only that partition; no marker is committed here. */
volatile uint8_t *eb_save_begin(volatile uint8_t *base, uint32_t game);

/* As above, base is the full cartridge SRAM, not the selected partition.
 * Physical records are not user-facing save slots. No clearing or writes. */
const volatile uint8_t *eb_save_record(const volatile uint8_t *base,
                                       uint32_t game, uint32_t index);

#endif
