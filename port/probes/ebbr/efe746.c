// SRC: $EF:E746 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_efe746(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    a = out[3];
    zero = a == 0;
    negative = a >> 15;
    zero = a == (2);
    carry = a >= (2);
    negative = (uint16_t)(a - (2)) >> 15;
    if (!zero) goto Lefe755;
    a = 0;
    zero = a == 0;
    negative = a >> 15;
    goto Lefe758;
Lefe755:
    a = 1;
    zero = a == 0;
    negative = a >> 15;
Lefe758:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
