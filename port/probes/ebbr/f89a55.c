// SRC: $F8:9A55 | ENTRY M=16 X=16 | DBR=$7E PBR=$F8
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_f89a55(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    a = 0;
    zero = a == 0;
    negative = a >> 15;
    x = a;
    a = out[4] & 255u;
    negative = a >> 7;
    zero = a < 128u;
    a = (a ^ 128u) - 128u;
    zero = a == (out[3]);
    carry = a >= (out[3]);
    negative = (uint16_t)(a - (out[3])) >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
