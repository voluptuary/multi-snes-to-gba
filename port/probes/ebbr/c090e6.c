// SRC: $C0:90E6 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c0914b(uint16_t first, uint16_t second, uint16_t third, uint16_t *out);
uint16_t leaf_c090e6(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t result;
    uint16_t rotated;
    uint16_t temp_0;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    temp_0 = a;
    out[5] = y;
    a = a ^ (out[5]);
    zero = a == 0;
    negative = a >> 15;
    out[5] = a;
    a = temp_0;
    zero = a == 0;
    negative = a >> 15;
    {
        uint16_t nested[] = {out[0] - 0, 0, carry | (overflow << 6) | (negative << 7) | (zero << 1), out[3], out[4]};
    a = leaf_c0914b(a, x, y, nested);
    x = nested[0];
    y = nested[1];
    carry = (nested[2] >> 0) & 1;
    overflow = (nested[2] >> 6) & 1;
    negative = (nested[2] >> 7) & 1;
    zero = (nested[2] >> 1) & 1;
    out[3] = nested[3];
    out[4] = nested[4];
    }
    rotated = out[5];
    result = (rotated << 1) | carry;
    out[5] = result;
    negative = result >> 15;
    zero = result == 0;
    carry = rotated >> 15;
    if (!carry) goto Lc090fe;
    a = a ^ (65535);
    zero = a == 0;
    negative = a >> 15;
    a = a + 1;
    zero = a == 0;
    negative = a >> 15;
Lc090fe:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
