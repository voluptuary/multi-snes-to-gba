#include "eb_party.h"
#include "eb_save.h"

static uint16_t seed_word(const uint8_t *p)
{
    return (uint16_t)(p[0] | (p[1] << 8));
}

// SRC: $C1:FD0E | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
void eb_game_seed(eb_game_seed_t *out, const uint8_t table[80])
{
    /* Four 20-byte entries at $D5:F5F5. The bounded index never
     * carries out of the shift/add product. */
    for (uint16_t i = 0; i < 4; ++i) {
        const uint8_t *row = table + 20*i;
        eb_member_seed_t *member = &out->party[i];
        member->level_input = seed_word(row+6);
        member->experience_input = seed_word(row+8);
        for (uint16_t j = 0; j < 14; ++j)
            member->items[j] = j < 10 ? row[10+j] : 0;
        member->scale = 0x400;
    }
    // SRC: $C1:FDF6 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
    /* Three ASLs wrap to 16 bits. No C/N/Z/V output is consumed here. */
    out->cash = seed_word(table+4);
    out->x = (uint16_t)(seed_word(table) << 3);
    out->y = (uint16_t)(seed_word(table+2) << 3);
}

// SRC: $C0:8E9A | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
#ifdef EB_COMPILED_FIELD
#include "eb_party_aot.h"
#else
/* ROM-free baseline only. The cartridge uses the compiled call graph. */
static uint16_t eb_random_draw(eb_party_t *p)
{
    /* XBA/SEP assembles the low bytes for the unsigned 8x8 product.
     * Only product bits 2..3 and 4..11 survive the two ROR pairs. */
    uint16_t x = p->random & 255, y = p->auxiliary & 255;
    uint16_t product = x*y;
    p->auxiliary = (uint16_t)((x << 8) + y + 0x6d);
    /* ADC carry enters bit 15, then BCC/ORA also sets it for odd sums. */
    uint32_t sum = p->random + ((product >> 2) & 3);
    p->random = (uint16_t)((sum >> 1) | ((sum & 1) << 15));
    return (uint8_t)(product >> 4);
}

// SRC: $C4:5F7B | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
static uint16_t eb_bounded_roll(eb_party_t *p, uint16_t maximum)
{
    return eb_random_draw(p) % (maximum + 1u);
}
#endif

void eb_party_draws(eb_party_t *party, uint16_t count)
{
    while (count--)
        (void)eb_random_draw(party);
}

// SRC: $C1:D08B | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static uint16_t gain(eb_party_t *p, uint16_t level, uint8_t current,
                     uint8_t rate, const uint8_t *weights, uint8_t early)
{
    /* M16/X16 JSR: A=level, incoming D+$0E/$0F=rate/current. The
     * early vitality/IQ paths bypass this call in the source too. */
#ifdef EB_COMPILED_FIELD
    if (!early)
        return eb_stat_growth(p, level, (uint16_t)(rate | (current << 8)), weights);
#endif
    int16_t deficit = (int16_t)(level*rate - 10*(current-2));
    if (deficit <= 0)
        return 0;
#ifndef EB_COMPILED_FIELD
    if (!early)
        return (uint16_t)(deficit * (weights[(level+1) & 3] + eb_bounded_roll(p, 3) - 1)) / 50u;
#endif
    return (uint16_t)deficit / 10u;
}

// SRC: $C1:D109 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
static uint32_t advance_fourth(eb_party_t *p, const uint8_t *growth, uint32_t game)
{
    /* X=0: silent, unequipped. The table puts vitality/IQ before luck;
     * preserve that draw order even though the member layout does not. */
    static const uint8_t order[] = {0, 1, 2, 3, 5, 6, 4};
    eb_member_t *m = &p->members[3];
    uint16_t level = m->level++;
    for (uint16_t i = 0; i < 7; ++i) {
        uint8_t *value = &m->stats[order[i]];
        uint16_t delta = gain(p, level, *value, growth[i], growth+7,
                              (i == 4 || i == 5) && level < 10);
        if (delta == UINT16_MAX)
            return 0;
        *value += delta;
    }
    /* CLC/SBC #1 selects random increments below a gap of two. */
    uint16_t target = 15*m->stats[5];
    m->hp = target >= m->hp+2 ? target : m->hp + 1 + eb_bounded_roll(p, 2);
    if (game == EB_GAME_EBGSB) {
        target = 5*m->stats[6];
        m->pp = target >= m->pp+2 ? target : m->pp + eb_bounded_roll(p, 2);
    }
    return 1;
}

// SRC: $C1:D8D0 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
uint32_t eb_party_init(eb_party_t *p, const eb_game_seed_t *seed,
                       const uint8_t growth[15], uint32_t game)
{
    if (!p || !seed || !growth || game > EB_GAME_EBGSB)
        return 0;
    const eb_member_seed_t *fourth = &seed->party[3];
    uint32_t next = growth[11] | (growth[12] << 8) |
                    (growth[13] << 16) | ((uint32_t)growth[14] << 24);
    /* Only the fourth member levels during the traced new-game path.
     * Reject inputs requiring the general experience/level loop. */
    if (!fourth->level_input || fourth->level_input > (game ? 15 : 27) ||
        fourth->experience_input >= next)
        return 0;
    for (uint16_t i = 0; i < 3; ++i)
        if (seed->party[i].level_input != 1 || seed->party[i].experience_input)
            return 0;
    for (uint16_t i = 0; i < 4; ++i) {
        eb_member_t *m = &p->members[i];
        m->experience = 0;
        m->level = 1;
        m->hp = 30;
        /* CPX #2: Beginnings branches on C, Giygas on Z. */
        m->pp = (game == EB_GAME_EBBR ? i >= 2 : i == 2) ? 0 : 10;
        for (uint16_t j = 0; j < 7; ++j)
            m->stats[j] = 2;
    }
    while (p->members[3].level < fourth->level_input)
        if (!advance_fourth(p, growth, game))
            return 0;
    // SRC: $C1:D9E9 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
    /* Paired ADC including low-word carry. No threshold crossing here. */
    p->members[3].experience += fourth->experience_input;
    return 1;
}
