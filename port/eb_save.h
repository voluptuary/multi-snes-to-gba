#ifndef EB_SAVE_H
#define EB_SAVE_H

#include <stdint.h>

enum { EB_SAVE_BYTES = 8192, EB_GAME_EBBR = 0, EB_GAME_EBGSB = 1 };
enum { EB_SAVE_SLOTS = 3, EB_RECORD_MAX = 0x550 };

/* Opaque primary/backup records, not a serialized C game state. */
typedef struct {
    uint8_t records[2][EB_RECORD_MAX];
} eb_slot_image_t;

/* Output of the $EF:0A68 primary-payload load into the menu buffers.
 * The three regions split the record body at payload offsets $1D9 and
 * $493. EBBR fills all $9D bytes of third; EBGSB fills only $4D and
 * leaves the rest untouched. pointer mirrors the first region's four
 * bytes at +$1D4 (source's $00A7 copy). */
enum { EB_LOAD_FIRST = 0x1D9, EB_LOAD_SECOND = 0x2BA, EB_LOAD_THIRD_MAX = 0x9D };
typedef struct {
    uint8_t first[EB_LOAD_FIRST];
    uint8_t second[EB_LOAD_SECOND];
    uint8_t third[EB_LOAD_THIRD_MAX];
    uint16_t pointer[2];
} eb_load_slot_t;

typedef struct {
    uint16_t row_parameter;
    uint8_t occupied;
    uint8_t name[6]; /* Fixed-width patch encoding, not a C string. */
} eb_file_row_t;

/* Read after startup repair. Returns zero for bad selectors or markers. */
uint32_t eb_file_row(const volatile uint8_t *base, uint32_t game,
                     uint32_t slot, eb_file_row_t *out);

/* Bits 0/1: payload checks pass for primary/backup respectively.
 * Header identity and whether the slot is occupied are separate checks. */
uint32_t eb_slot_payload_mask(const eb_slot_image_t *image, uint32_t game);

/* RAM only. Pass the selected patch's 20-byte record prefix (not NUL).
 * Low two bits identify replaced copies. Both failed payloads also set
 * EB_PAIR_LOST. No caller should write back on EB_REPAIR_ERROR. */
enum { EB_PREFIX_BYTES = 20, EB_PAIR_LOST = 4, EB_REPAIR_ERROR = 8 };
uint32_t eb_slot_repair(eb_slot_image_t *image, uint32_t game,
                        const uint8_t *prefix);

/* Startup only. Supply separate scratch RAM and the verified patch prefix.
 * Returns lost-slot bits 0..2 or EB_REPAIR_ERROR. Marker mismatch formats
 * the selected title, never its neighbor. */
uint32_t eb_save_startup(volatile uint8_t *base, uint32_t game,
                         const uint8_t *prefix, eb_slot_image_t *scratch);

/* Menu actions after startup. Copy requires an empty destination.
 * Invoke erase only after explicit confirmation in the menu. */
uint32_t eb_slot_copy(volatile uint8_t *base, uint32_t game,
                      uint32_t source, uint32_t destination);
uint32_t eb_slot_erase(volatile uint8_t *base, uint32_t game,
                       uint32_t slot, const uint8_t *prefix);

/* Zero-based slot. Return 0 for invalid requests or unformatted SRAM.
 * Call only with a complete, patch-formatted pair in separate RAM.
 * Loading preserves damaged records for inspection; storing requires
 * both payload checks to pass. Neither operation changes the marker. */
uint32_t eb_slot_load(const volatile uint8_t *base, uint32_t game,
                      uint32_t slot, eb_slot_image_t *out);

/* Stage the primary record's payload (the pair's first record only)
 * into the three regions used by the file menu and loader. No header
 * or checksum validation; returns nonzero on success. Invalid inputs
 * leave the output untouched. */
uint32_t eb_load_slot(const volatile uint8_t *base, uint32_t game,
                      uint32_t slot, eb_load_slot_t *out);
uint32_t eb_slot_store(volatile uint8_t *base, uint32_t game,
                       uint32_t slot, const eb_slot_image_t *in);

enum { EB_SPEED_OFFSET = 0xe1, EB_SOUND_OFFSET = 0xe2, EB_WINDOW_OFFSET = 0x1f8 };
/* Settings only. Preserve each record's other payload bytes, including
 * its own clock mirror, until a live game state is available. */
uint32_t eb_slot_settings(volatile uint8_t *base, uint32_t game, uint32_t slot,
                          eb_slot_image_t *scratch, const uint8_t settings[3]);

/* Base must cover both game partitions. SRAM is byte-wide on GBA.
 * Returns the selected partition for scanning, or NULL on invalid choice.
 * A bad marker clears only that partition; no marker is committed here. */
volatile uint8_t *eb_save_begin(volatile uint8_t *base, uint32_t game);

/* As above, base is the full cartridge SRAM, not the selected partition.
 * Physical records are not user-facing save slots. No clearing or writes. */
const volatile uint8_t *eb_save_record(const volatile uint8_t *base,
                                       uint32_t game, uint32_t index);

#endif
