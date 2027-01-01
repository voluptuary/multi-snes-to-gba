// SRC: $F3:AE4C | ENTRY M=16 X=16 | DBR=$7E PBR=$F3
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_f3ae4c(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    a = a & (255);
    zero = a == 0;
    negative = a >> 15;
    if (!zero) goto Lf3ae57;
    a = 1;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
Lf3ae57:
    a = a - 1;
    zero = a == 0;
    negative = a >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
