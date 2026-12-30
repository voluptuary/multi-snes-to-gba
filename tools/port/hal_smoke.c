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

/* $C0:64E3: seeded queue behavior, including current-kind suppression,
 * repeated noncurrent kinds, four-slot wrap and fifth-write overwrite. */
static void check_event_queue(void)
{
    static const uint32_t seed_scripts[4] = {
        0x00111111u, 0x00222222u, 0x00333333u, 0x00444444u
    };
    static const uint16_t seed_kinds[4] = {0x11, 0x22, 0x33, 0x44};
    static const uint16_t pair_kinds[5] = {8, 9, 10, 11, 12};
    static const uint32_t pair_scripts[5] = {
        0x00f3ffa6u, 0x00c5e70bu, 0x00cf0615u, 0x00cf04dau, 0x00e1f2a3u
    };
    eb_event_queue_t queue, saved;
    uint32_t expected_scripts[4];
    uint16_t expected_kinds[4];

    for (uint32_t i = 0; i < 4; ++i) {
        queue.scripts[i] = seed_scripts[i];
        queue.kinds[i] = seed_kinds[i];
    }
    queue.read = 2;
    queue.write = 1;
    queue.current = 0x1234;
    queue.pending = 0;

    /* The current kind is suppressed even with a new script; pending,
     * write, read, current and all four pairs stay untouched. */
    saved = queue;
    eb_queue_event(&queue, 0x1234, 0x00aabbccu);
    assert(!memcmp(&queue, &saved, sizeof queue));
    eb_queue_event(&queue, 0x1234, 0x00ffffffu);
    assert(!memcmp(&queue, &saved, sizeof queue));

    /* Repeated noncurrent kinds each take the next slot. */
    eb_queue_event(&queue, 0x0005, 0x00123456u);
    assert(queue.kinds[1] == 0x0005 && queue.scripts[1] == 0x00123456u);
    assert(queue.kinds[0] == saved.kinds[0] && queue.scripts[0] == saved.scripts[0]);
    assert(queue.kinds[2] == saved.kinds[2] && queue.scripts[2] == saved.scripts[2]);
    assert(queue.kinds[3] == saved.kinds[3] && queue.scripts[3] == saved.scripts[3]);
    assert(queue.write == 2 && queue.pending == 1);
    assert(queue.read == 2 && queue.current == 0x1234);
    eb_queue_event(&queue, 0x0005, 0x00654321u);
    assert(queue.kinds[2] == 0x0005 && queue.scripts[2] == 0x00654321u);
    assert(queue.kinds[1] == 0x0005 && queue.scripts[1] == 0x00123456u);
    assert(queue.kinds[3] == saved.kinds[3] && queue.scripts[3] == saved.scripts[3]);
    assert(queue.write == 3 && queue.pending == 1);
    assert(queue.read == 2 && queue.current == 0x1234);

    /* Fresh seeded ring: four writes wrap back to zero; the fifth
     * overwrites slot zero with a distinct kind and bank byte. */
    for (uint32_t i = 0; i < 4; ++i) {
        queue.scripts[i] = expected_scripts[i] = seed_scripts[i];
        queue.kinds[i] = expected_kinds[i] = seed_kinds[i];
    }
    queue.read = 3;
    queue.write = 0;
    queue.current = 0x1234;
    queue.pending = 0;
    for (uint32_t n = 0; n < 5; ++n) {
        const uint32_t slot = n & 3u;
        expected_kinds[slot] = pair_kinds[n];
        expected_scripts[slot] = pair_scripts[n];
        eb_queue_event(&queue, pair_kinds[n], pair_scripts[n]);
        for (uint32_t i = 0; i < 4; ++i) {
            assert(queue.kinds[i] == expected_kinds[i]);
            assert(queue.scripts[i] == expected_scripts[i]);
            assert((queue.scripts[i] >> 16) == (expected_scripts[i] >> 16));
        }
        assert(queue.write == ((slot + 1) & 3u));
        assert(queue.read == 3);
        assert(queue.current == 0x1234);
        assert(queue.pending == 1);
    }
    /* After the fifth write, slot zero holds the fifth pair and the
     * other three pairs still hold entries 1..3. */
    assert(queue.kinds[0] == pair_kinds[4] && queue.scripts[0] == pair_scripts[4]);
    assert(queue.kinds[1] == pair_kinds[1] && queue.scripts[1] == pair_scripts[1]);
    assert(queue.kinds[2] == pair_kinds[2] && queue.scripts[2] == pair_scripts[2]);
    assert(queue.kinds[3] == pair_kinds[3] && queue.scripts[3] == pair_scripts[3]);
}

/* $C0:75DD cold-map dequeue helper: success at each read position
 * including index wrap and pending clear, then byte-exact rejection for
 * null, empty, invalid read and kind/script (including bank) mismatch. */
static void check_queue_take(void)
{
    static const uint16_t seed_kinds[4] = {0x11, 0x22, 0x33, 0x44};
    static const uint32_t seed_scripts[4] = {
        0x00111111u, 0x00222222u, 0x00333333u, 0x00444444u
    };
    static const uint16_t cold_kinds[4] = {8, 9, 10, 11};
    static const uint32_t cold_scripts[4] = {
        0x00c5e70bu, 0x00c5e70cu, 0x00c5e70du, 0x00c5e70eu
    };
    static const uint16_t invalid_reads[] = {4, 5, 0xffff};
    eb_event_queue_t queue, expected, saved;

    /* Four read positions, pending set and clear, write kept distinct so
     * the ring is nonempty; slots and write must survive unchanged. */
    for (uint32_t read = 0; read < 4; ++read) {
        for (uint32_t pending = 0; pending < 2; ++pending) {
            for (uint32_t i = 0; i < 4; ++i) {
                queue.kinds[i] = seed_kinds[i];
                queue.scripts[i] = seed_scripts[i];
            }
            queue.read = (uint16_t)read;
            queue.write = (uint16_t)((read + 1) & 3);
            queue.current = 0x7777;
            queue.pending = (uint16_t)pending;
            expected = queue;
            expected.pending = 0;
            expected.current = seed_kinds[read];
            expected.read = (uint16_t)((read + 1) & 3);
            assert(eb_queue_take(&queue, seed_kinds[read], seed_scripts[read]) == 1);
            assert(!memcmp(&queue, &expected, sizeof queue));
        }
    }

    /* Kind, low script, bank script and extra high byte mismatches, then
     * the empty ring (read == write) with matching head bytes. */
    for (uint32_t read = 0; read < 4; ++read) {
        for (uint32_t i = 0; i < 4; ++i) {
            queue.kinds[i] = cold_kinds[i];
            queue.scripts[i] = cold_scripts[i];
        }
        queue.read = (uint16_t)read;
        queue.write = (uint16_t)((read + 1) & 3);
        queue.current = 0x1234;
        queue.pending = 1;
        const uint16_t kind = cold_kinds[read];
        const uint32_t script = cold_scripts[read];
        saved = queue;
        assert(eb_queue_take(&queue, (uint16_t)(kind ^ 1u), script) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
        assert(eb_queue_take(&queue, kind, script ^ 1u) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
        assert(eb_queue_take(&queue, kind, script ^ 0x00010000u) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
        assert(eb_queue_take(&queue, kind, script ^ 0x01000000u) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
        /* Explicit bank change on the cold $C5:E70B script. */
        assert(eb_queue_take(&queue, kind, 0x00c6e70bu) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
        queue.write = queue.read;
        saved = queue;
        assert(eb_queue_take(&queue, kind, script) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
    }

    /* Out-of-range read indices (including read == write) and null. */
    for (uint32_t i = 0; i < 4; ++i) {
        queue.kinds[i] = cold_kinds[i];
        queue.scripts[i] = cold_scripts[i];
    }
    for (uint32_t i = 0; i < sizeof invalid_reads / sizeof invalid_reads[0]; ++i) {
        queue.read = invalid_reads[i];
        queue.write = 1;
        queue.current = 0x1234;
        queue.pending = 1;
        saved = queue;
        assert(eb_queue_take(&queue, 8, 0x00c5e70bu) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
        queue.write = invalid_reads[i];
        saved = queue;
        assert(eb_queue_take(&queue, 8, 0x00c5e70bu) == 0);
        assert(!memcmp(&queue, &saved, sizeof queue));
    }
    assert(eb_queue_take(NULL, 8, 0x00c5e70bu) == 0);
    assert(eb_queue_take(NULL, 0, 0) == 0);
}

/* $C0:404F normal dry-floor input. Literal table for the 16 D-pad masks
 * with unrelated buttons clear and with every non-direction bit set. */
static void check_walk_direction(void)
{
    static const uint16_t expected_dir[16] = {
        0xffff, 2, 6, 0xffff, 0, 1, 7, 0xffff,
        4, 3, 5, 0xffff, 0xffff, 0xffff, 0xffff, 0xffff
    };
    static const uint16_t extras[] = {
        0x0000, 0x0001, 0x0002, 0x0004, 0x0008, 0x000f,
        0x0100, 0x0200, 0x0300, 0x030f, 0x0f00, 0xff0f
    };
    for (uint16_t mask = 0; mask < 16; ++mask) {
        for (uint32_t e = 0; e < sizeof extras / sizeof extras[0]; ++e) {
            const uint16_t keys = (uint16_t)((mask << 4) | extras[e]);
            assert(eb_walk_direction(keys) == expected_dir[mask]);
        }
    }
}

/* Normal dry-floor step: fractional coordinates exercise carry/borrow
 * across the 16.16 boundary on a clear 64x64 ring. */
static void check_walk_step_clear(void)
{
    static const uint32_t dx[8] = {
        0x00000000u, 0x0000f8e6u, 0x00016000u, 0x0000f8e6u,
        0x00000000u, 0xffff071au, 0xfffea000u, 0xffff071au
    };
    static const uint32_t dy[8] = {
        0xfffea000u, 0xffff071au, 0x00000000u, 0x0000f8e6u,
        0x00016000u, 0x0000f8e6u, 0x00000000u, 0xffff071au
    };
    static const uint32_t start_x[] = {
        0x00123456u, 0x0000f800u, 0x00010000u, 0x00008000u,
        0xffff0000u, 0x0012a000u, 0x00120100u, 0x00124000u
    };
    static const uint32_t start_y[] = {
        0x00abcdefu, 0x00000800u, 0x00020000u, 0x00001000u,
        0x0000ffffu, 0x0076a000u, 0x00760100u, 0x00345678u
    };
    uint8_t ring[64 * 64];
    memset(ring, 0, sizeof ring);

    for (uint32_t s = 0; s < sizeof start_x / sizeof start_x[0]; ++s) {
        for (uint16_t dir = 0; dir < 8; ++dir) {
            eb_walk_position_t pos;
            pos.x = start_x[s];
            pos.y = start_y[s];
            assert(eb_walk_step(&pos, ring, dir) == 1);
            assert(pos.x == (uint32_t)(start_x[s] + dx[dir]));
            assert(pos.y == (uint32_t)(start_y[s] + dy[dir]));
        }
    }

    /* Explicit carry (east, north-east) and borrow (west, south-west). */
    eb_walk_position_t pos;
    pos.x = 0x0012a000u;
    pos.y = 0x00345678u;
    assert(eb_walk_step(&pos, ring, 2) == 1);
    assert(pos.x == 0x00140000u && pos.y == 0x00345678u);
    pos.x = 0x00124000u;
    pos.y = 0x00345678u;
    assert(eb_walk_step(&pos, ring, 6) == 1);
    assert(pos.x == 0x0010e000u && pos.y == 0x00345678u);
    pos.x = 0x00122000u;
    pos.y = 0x00760100u;
    assert(eb_walk_step(&pos, ring, 1) == 1);
    assert(pos.x == 0x001318e6u && pos.y == 0x0075081au);
    pos.x = 0x00120100u;
    pos.y = 0x0076a000u;
    assert(eb_walk_step(&pos, ring, 5) == 1);
    assert(pos.x == 0x0011081au && pos.y == 0x007798e6u);

    /* Same paired offsets through the door-enabled entry with no door. */
    for (uint16_t dir = 0; dir < 8; ++dir) {
        pos.x = 0x00123456u;
        pos.y = 0x00abcdefu;
        assert(eb_walk_to_door(&pos, ring, dir, NULL) == 1);
        assert(pos.x == (uint32_t)(0x00123456u + dx[dir]));
        assert(pos.y == (uint32_t)(0x00abcdefu + dy[dir]));
    }
}

/* Invalid directions, null pointers and blocked tiles preserve any
 * available position and report no movement. */
static void check_walk_guards(void)
{
    static const uint16_t invalid_dirs[] = {8, 9, 15, 0xffff};
    uint8_t ring[64 * 64];
    uint8_t blocked[64 * 64];
    eb_walk_position_t pos;
    memset(ring, 0, sizeof ring);
    memset(blocked, 0xc0, sizeof blocked);

    for (uint32_t i = 0; i < sizeof invalid_dirs / sizeof invalid_dirs[0]; ++i) {
        const uint16_t dir = invalid_dirs[i];
        pos.x = 0x00123456u;
        pos.y = 0x00abcdefu;
        assert(eb_walk_step(&pos, ring, dir) == 0);
        assert(pos.x == 0x00123456u && pos.y == 0x00abcdefu);
        assert(eb_walk_to_door(&pos, ring, dir, NULL) == 0);
        assert(pos.x == 0x00123456u && pos.y == 0x00abcdefu);
        assert(eb_walk_x(0x00123456u, dir) == 0x00123456u);
        assert(eb_walk_y(0x00abcdefu, dir) == 0x00abcdefu);
    }

    pos.x = 0x00123456u;
    pos.y = 0x00abcdefu;
    assert(eb_walk_step(NULL, ring, 0) == 0);
    assert(eb_walk_step(&pos, NULL, 0) == 0);
    assert(eb_walk_to_door(NULL, ring, 0, NULL) == 0);
    assert(eb_walk_to_door(&pos, NULL, 0, NULL) == 0);
    assert(pos.x == 0x00123456u && pos.y == 0x00abcdefu);

    uint16_t direction = 2;
    assert(eb_walk_collision(NULL, 0x0840, 0x06e8, &direction) == 0xc0);
    assert(direction == 2);
    assert(eb_walk_collision(ring, 0x0840, 0x06e8, NULL) == 0xc0);
    direction = 8;
    assert(eb_walk_collision(ring, 0x0840, 0x06e8, &direction) == 0xc0);
    assert(direction == 8);

    /* Fully blocked ring: no direction commits or reports a move. */
    for (uint16_t dir = 0; dir < 8; ++dir) {
        pos.x = 0x00101234u;
        pos.y = 0x00101234u;
        assert(eb_walk_step(&pos, blocked, dir) == 0);
        assert(pos.x == 0x00101234u && pos.y == 0x00101234u);
        assert(eb_walk_to_door(&pos, blocked, dir, NULL) == 0);
        assert(pos.x == 0x00101234u && pos.y == 0x00101234u);
    }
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
    check_event_queue();
    check_queue_take();
    check_walk_direction();
    check_walk_step_clear();
    check_walk_guards();
    assert(eb_walk_x(0xffff0000u, 2) == 0x6000);
    assert(eb_walk_y(0x6000, 0) == 0xffff0000u);
    assert(eb_walk_x(0, 3) == 63718 && eb_walk_y(0, 3) == 63718);
    assert(eb_walk_x(42, 8) == 42 && eb_walk_y(42, 0xffff) == 42);
    return 0;
}
