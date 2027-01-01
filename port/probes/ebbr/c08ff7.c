// SRC: $C0:8FF7 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c08ff7(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t factor;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t product;
    uint32_t sum;
    uint16_t temp_0;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    a = (a << 8) | (a >> 8);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    if (zero) goto Lc09022;
    a = (a << 8) | (a >> 8);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    temp_0 = a & 255;
    a = (a & 0xff00u) | ((y) & 255);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    factor = a & 255;
    product = factor * (a >> 8);
    a = product;
    zero = a == 0;
    negative = a >> 15;
    y = a;
    zero = y == 0;
    negative = y >> 15;
    a = (a & 0xff00u) | ((temp_0) & 255);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    product = factor * (a & 255);
    a = y;
    zero = a == 0;
    negative = a >> 15;
    a = (a << 8) | (a >> 8);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    a = a & (65280);
    zero = a == 0;
    negative = a >> 15;
    carry = 0;
    sum = (uint32_t)a + (product) + carry;
    overflow = (~(a ^ (product)) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    negative = a >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
Lc09022:
    a = (a & 0xff00u) | ((y) & 255);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    factor = a & 255;
    product = factor * (a >> 8);
    a = product;
    zero = a == 0;
    negative = a >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
