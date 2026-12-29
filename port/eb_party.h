#ifndef EB_PARTY_H
#define EB_PARTY_H

#include <stdint.h>

/* New-game projections, not serialized save records. */
typedef struct {
    uint16_t level_input, experience_input, scale;
    uint8_t items[14];
} eb_member_seed_t;

typedef struct {
    uint16_t x, y, cash;
    eb_member_seed_t party[4];
} eb_game_seed_t;

typedef struct {
    uint32_t experience;
    uint16_t hp, pp;
    uint8_t level, stats[7];
} eb_member_t;

typedef struct {
    uint16_t random, auxiliary;
    eb_member_t members[4];
} eb_party_t;

void eb_game_seed(eb_game_seed_t *out, const uint8_t table[80]);
void eb_party_draws(eb_party_t *party, uint16_t count);
/* Caller supplies the two RNG words. Growth data: fourth member's seven
 * rates, four cycle weights, little-endian next-level XP threshold. */
uint32_t eb_party_init(eb_party_t *party, const eb_game_seed_t *seed,
                       const uint8_t growth[15], uint32_t game);

#endif
