#include "eb_intro.h"
#include "eb_save.h"

// SRC: $C0:64E3 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
void eb_queue_event(eb_event_queue_t *queue, uint16_t kind, uint32_t script)
{
    /* CMP/BEQ suppresses the current kind, not the most recent enqueue.
     * The source masks the increment to two bits and has no full check. */
    if (kind == queue->current)
        return;
    uint16_t slot = queue->write & 3;
    queue->kinds[slot] = kind;
    queue->scripts[slot] = script;
    queue->write = (slot + 1) & 3;
    queue->pending = 1;
}

// SRC: $C0:64D4 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
uint32_t eb_intro_prepare(eb_intro_t *intro, uint32_t game, uint32_t speed)
{
    if (!intro || game > EB_GAME_EBGSB || speed < 1 || speed > 3)
        return 0;
    eb_event_queue_t *q = &intro->queue;
    q->read = q->write = 0;
    q->current = 0xffff;
    q->pending = 0;
    for (uint16_t i = 0; i < 4; ++i) {
        q->kinds[i] = 0;
        q->scripts[i] = 0;
    }

    // SRC: $C0:B65F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
    /* Second placement at $C1:FE9A, distinct from saved return coordinates.
     * Only project A/X and direction; no sprite publication yet. */
    const uint8_t ebb = game == EB_GAME_EBBR;
    intro->x = ebb ? 0x1f8c : 0x0840;
    intro->y = ebb ? 0x0d69 : 0x06e8;
    intro->direction = ebb ? 4 : 2;

    // SRC: $C4:6881 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
    // SRC: $C4:6594 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
    /* A=$FF hits BEQ. Cold actor word $00C0, zero followers. */
    intro->actor_flags = 0x00c0 | 0xc000;
    eb_queue_event(q, 8, ebb ? 0xf3ffa6 : 0xc5e70b);
    intro->foreground = ebb ? 0xf3febe : 0xc7de2b;
    intro->flags[0] = intro->flags[1] = 0;
    intro->intro_mode = 0;
    intro->text_rate = intro->text_index = intro->text_delay = 0;
    if (ebb)
        return 1; /* $C1:FEBC dispatches before text-speed setup. */

    // SRC: $C2:165E | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
    /* A=11, X=1. One-based flag, SEP limits ORA and STA to a byte. */
    intro->flags[1] |= 1u << 2;
    intro->intro_mode = 1;
    // SRC: $C1:FEC9 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
    /* $C3:FB1F arithmetic progression. CMP #3 uses Z; shifts on
     * IDs 1 and 2 never carry. No N/V outputs cross the boundary. */
    intro->text_index = (uint16_t)(speed-1);
    intro->text_rate = 0x12000u - intro->text_index * 0x800u;
    intro->text_delay = speed == 3 ? 0 : 30*speed;
    return 1;
}
