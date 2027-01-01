// SRC: $F8:F0BD | ENTRY M=16 X=16 | DBR=$7E PBR=$F8
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_f8f0bd(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t result;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    a = out[3];
    zero = a == 0;
    negative = a >> 15;
    if (!zero) goto Lf8f0c5;
    goto Lf8f0c8;
Lf8f0c5:
    result = out[3] - 1;
    zero = result == 0;
    negative = result >> 15;
    out[3] = result;
Lf8f0c8:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
