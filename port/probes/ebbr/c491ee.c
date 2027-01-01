// SRC: $C4:91EE | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c090e6(uint16_t first, uint16_t second, uint16_t third, uint16_t *out);
uint16_t leaf_c491ee(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 1;
    uint16_t local_2;
    uint16_t negative = a >> 15;
    uint16_t overflow = 0;
    uint32_t sum;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = a == 0;
    local_2 = a;
    a = x;
    zero = a == 0;
    negative = a >> 15;
    carry = 1;
    sum = (uint32_t)a + ((0xffffu ^ (local_2))) + carry;
    overflow = (~(a ^ ((0xffffu ^ (local_2)))) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    negative = a >> 15;
    a = (a << 8) | (a >> 8);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    a = a & (65280);
    zero = a == 0;
    negative = a >> 15;
    {
        uint16_t nested[] = {out[0] - 14, 0, carry | (overflow << 6) | (negative << 7) | (zero << 1), out[3], out[4], out[5]};
    a = leaf_c090e6(a, x, y, nested);
    x = nested[0];
    y = nested[1];
    carry = (nested[2] >> 0) & 1;
    overflow = (nested[2] >> 6) & 1;
    negative = (nested[2] >> 7) & 1;
    zero = (nested[2] >> 1) & 1;
    out[3] = nested[3];
    out[4] = nested[4];
    out[5] = nested[5];
    }
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
