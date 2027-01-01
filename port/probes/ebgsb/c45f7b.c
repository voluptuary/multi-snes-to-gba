// SRC: $C4:5F7B | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c08e9a(uint16_t first, uint16_t second, uint16_t third, uint16_t *out);
uint16_t leaf_c09231(uint16_t first, uint16_t second, uint16_t third, uint16_t *out);
uint16_t leaf_c45f7b(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 1;
    uint16_t local_14;
    uint16_t negative = a >> 15;
    uint16_t overflow = 0;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = a == 0;
    x = a;
    zero = x == 0;
    negative = x >> 15;
    local_14 = x;
    {
        uint16_t nested[] = {out[0] - 16, 0, carry | (overflow << 6) | (negative << 7) | (zero << 1), out[3], out[4]};
    a = leaf_c08e9a(a, x, y, nested);
    x = nested[0];
    y = nested[1];
    carry = (nested[2] >> 0) & 1;
    overflow = (nested[2] >> 6) & 1;
    negative = (nested[2] >> 7) & 1;
    zero = (nested[2] >> 1) & 1;
    out[3] = nested[3];
    out[4] = nested[4];
    }
    x = local_14;
    zero = x == 0;
    negative = x >> 15;
    y = x;
    zero = y == 0;
    negative = y >> 15;
    y = y + 1;
    zero = y == 0;
    negative = y >> 15;
    {
        uint16_t nested[] = {out[0] - 16, 0, carry | (overflow << 6) | (negative << 7) | (zero << 1), out[5], out[6]};
    a = leaf_c09231(a, x, y, nested);
    x = nested[0];
    y = nested[1];
    carry = (nested[2] >> 0) & 1;
    overflow = (nested[2] >> 6) & 1;
    negative = (nested[2] >> 7) & 1;
    zero = (nested[2] >> 1) & 1;
    out[5] = nested[3];
    out[6] = nested[4];
    }
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
