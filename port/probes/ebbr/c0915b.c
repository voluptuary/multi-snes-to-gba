// SRC: $C0:915B | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c0915b(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t result;
    uint16_t rotated;
    uint32_t sum;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    out[3] = a;
    out[4] = y;
    a = 0;
    zero = a == 0;
    negative = a >> 15;
    y = 16;
    zero = y == 0;
    negative = y >> 15;
Lc09167:
    rotated = out[3];
    result = (rotated << 1) | carry;
    out[3] = result;
    negative = result >> 15;
    zero = result == 0;
    carry = rotated >> 15;
    rotated = a;
    a = (rotated << 1) | carry;
    zero = a == 0;
    negative = a >> 15;
    carry = rotated >> 15;
    zero = a == (out[4]);
    carry = a >= (out[4]);
    negative = (uint16_t)(a - (out[4])) >> 15;
    if (!carry) goto Lc09173;
    sum = (uint32_t)a + ((0xffffu ^ (out[4]))) + carry;
    overflow = (~(a ^ ((0xffffu ^ (out[4])))) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    negative = a >> 15;
Lc09173:
    y = y - 1;
    zero = y == 0;
    negative = y >> 15;
    if (!zero) goto Lc09167;
    y = a;
    zero = y == 0;
    negative = y >> 15;
    a = out[3];
    zero = a == 0;
    negative = a >> 15;
    rotated = a;
    a = (rotated << 1) | carry;
    zero = a == 0;
    negative = a >> 15;
    carry = rotated >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
