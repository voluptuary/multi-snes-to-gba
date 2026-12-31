#ifndef EB_SPRITE_H
#define EB_SPRITE_H

#include <stdint.h>

/* Native GBA OBJ metadata derived from the source engine's OBJ-select byte.
 * The source base/name fields are retained as logical identifiers: a build-
 * time asset map must resolve them to GBA OBJ tile indices before publication.
 */
typedef struct {
    uint8_t small_shape;
    uint8_t small_size;
    uint8_t large_shape;
    uint8_t large_size;
    uint8_t name_select;
    uint16_t source_base_word;
} eb_sprite_mode_t;

typedef struct {
    uint8_t source_obsel;
    eb_sprite_mode_t mode;
} eb_sprite_state_t;

typedef struct {
    uint16_t x;
    uint16_t y;
    uint16_t attr2;
    uint8_t size;
} eb_sprite_request_t;

/* Decode the supported OBJ-select contract into the GBA's per-OBJ size model.
 * Returns zero for unimplemented source size encodings, without modifying out.
 */
uint32_t eb_sprite_mode_decode(uint8_t select, eb_sprite_mode_t *out);

/* Native semantic binding for the ordered source byte/OBSEL effect. Rejects
 * unsupported size pairs without changing state; never models an SNES bus.
 */
uint32_t eb_sprite_native_configure(eb_sprite_state_t *state, uint8_t select);

/* Build one GBA OAM record. `size` selects the source small/large class and
 * `tile` is already resolved by the converted-asset table. The target object
 * record is changed only on success.
 */
uint32_t eb_sprite_oam_record(const eb_sprite_mode_t *mode,
                              const eb_sprite_request_t *request,
                              uint16_t out[4]);

#endif
