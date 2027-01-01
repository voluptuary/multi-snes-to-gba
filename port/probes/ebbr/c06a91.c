// SRC: $C0:6A91 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c06a91(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    y = a;
    zero = y == 0;
    negative = y >> 15;
    x = 39043;
    zero = x == 0;
    negative = x >> 15;
    a = out[5];
    zero = a == 0;
    negative = a >> 15;
    zero = a == (7);
    carry = a >= (7);
    negative = (uint16_t)(a - (7)) >> 15;
    if (zero) goto Lc06ac9;
    zero = a == (8);
    carry = a >= (8);
    negative = (uint16_t)(a - (8)) >> 15;
    if (zero) goto Lc06ac9;
    zero = y == (0);
    carry = 1;
    negative = (uint16_t)(y - (0)) >> 15;
    if (!zero) goto Lc06ab1;
    a = 7;
    zero = a == 0;
    negative = a >> 15;
    out[5] = a;
    goto Lc06ab7;
Lc06ab1:
    a = 8;
    zero = a == 0;
    negative = a >> 15;
    out[5] = a;
Lc06ab7:
    x = 39039;
    zero = x == 0;
    negative = x >> 15;
    a = out[4];
    zero = a == 0;
    negative = a >> 15;
    a = a & (65534);
    zero = a == 0;
    negative = a >> 15;
    out[4] = a;
    a = 65535;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
Lc06ac9:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
