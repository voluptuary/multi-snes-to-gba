// SRC: $C0:9032 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c09032(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t factor;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t product;
    uint16_t result;
    uint32_t sum;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    out[5] = y;
    out[6] = a;
    out[4] = 0;
    result = out[7] + 1;
    zero = result == 0;
    negative = result >> 15;
    out[7] = result;
    a = ((out[5] >> 8) | ((out[6] & 255u) << 8));
    zero = a == 0;
    negative = a >> 15;
    a = (a & 0xff00u) | ((y) & 255);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    factor = a & 255;
    product = factor * (a >> 8);
    y = ((out[5] >> 8) | ((out[6] & 255u) << 8));
    zero = y == 0;
    negative = y >> 15;
    a = product;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
    a = y;
    zero = a == 0;
    negative = a >> 15;
    factor = a & 255;
    product = factor * (a >> 8);
    a = out[6];
    zero = a == 0;
    negative = a >> 15;
    a = (a & 0xff00u) | ((out[5]) & 255);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    y = a;
    zero = y == 0;
    negative = y >> 15;
    a = product;
    zero = a == 0;
    negative = a >> 15;
    carry = 0;
    sum = (uint32_t)a + (((out[3] >> 8) | ((out[4] & 255u) << 8))) + carry;
    overflow = (~(a ^ (((out[3] >> 8) | ((out[4] & 255u) << 8)))) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    negative = a >> 15;
    { uint16_t view = a; out[3] = (out[3] & 255u) | (view << 8); out[4] = (out[4] & 0xff00u) | (view >> 8); }
    a = y;
    zero = a == 0;
    negative = a >> 15;
    factor = a & 255;
    product = factor * (a >> 8);
    a = ((out[3] >> 8) | ((out[4] & 255u) << 8));
    zero = a == 0;
    negative = a >> 15;
    carry = 0;
    sum = (uint32_t)a + (product) + carry;
    overflow = (~(a ^ (product)) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    negative = a >> 15;
    { uint16_t view = a; out[3] = (out[3] & 255u) | (view << 8); out[4] = (out[4] & 0xff00u) | (view >> 8); }
    a = out[3];
    zero = a == 0;
    negative = a >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
