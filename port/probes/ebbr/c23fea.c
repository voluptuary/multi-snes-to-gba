// SRC: $C2:3FEA | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c23fea(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    zero = a == (42);
    carry = a >= (42);
    negative = (uint16_t)(a - (42)) >> 15;
    if (zero) goto Lc24000;
    zero = a == (43);
    carry = a >= (43);
    negative = (uint16_t)(a - (43)) >> 15;
    if (zero) goto Lc24000;
    zero = a == (46);
    carry = a >= (46);
    negative = (uint16_t)(a - (46)) >> 15;
    if (zero) goto Lc24000;
    zero = a == (47);
    carry = a >= (47);
    negative = (uint16_t)(a - (47)) >> 15;
    if (!zero) goto Lc24005;
Lc24000:
    a = 1;
    zero = a == 0;
    negative = a >> 15;
    goto Lc24008;
Lc24005:
    a = 0;
    zero = a == 0;
    negative = a >> 15;
Lc24008:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
