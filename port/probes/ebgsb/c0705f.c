// SRC: $C0:705F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c0705f(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    y = 1;
    zero = y == 0;
    negative = y >> 15;
    x = out[4];
    zero = x == 0;
    negative = x >> 15;
    zero = a == (256);
    carry = a >= (256);
    negative = (uint16_t)(a - (256)) >> 15;
    if (zero) goto Lc0707d;
    zero = a == (0);
    carry = 1;
    negative = (uint16_t)(a - (0)) >> 15;
    if (zero) goto Lc07093;
    zero = a == (768);
    carry = a >= (768);
    negative = (uint16_t)(a - (768)) >> 15;
    if (zero) goto Lc070a9;
    zero = a == (512);
    carry = a >= (512);
    negative = (uint16_t)(a - (512)) >> 15;
    if (zero) goto Lc070ba;
    goto Lc070c9;
Lc0707d:
    zero = x == (0);
    carry = 1;
    negative = (uint16_t)(x - (0)) >> 15;
    if (zero) goto Lc07088;
    a = x;
    zero = a == 0;
    negative = a >> 15;
    a = a & (3);
    zero = a == 0;
    negative = a >> 15;
    if (zero) goto Lc0708b;
Lc07088:
    y = 0;
    zero = y == 0;
    negative = y >> 15;
Lc0708b:
    a = 2;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
    goto Lc070c9;
Lc07093:
    zero = x == (0);
    carry = 1;
    negative = (uint16_t)(x - (0)) >> 15;
    if (zero) goto Lc0709e;
    a = x;
    zero = a == 0;
    negative = a >> 15;
    a = a & (3);
    zero = a == 0;
    negative = a >> 15;
    if (zero) goto Lc070a1;
Lc0709e:
    y = 0;
    zero = y == 0;
    negative = y >> 15;
Lc070a1:
    a = 6;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
    goto Lc070c9;
Lc070a9:
    a = x;
    zero = a == 0;
    negative = a >> 15;
    a = a & (7);
    zero = a == 0;
    negative = a >> 15;
    if (zero) goto Lc070b2;
    y = 0;
    zero = y == 0;
    negative = y >> 15;
Lc070b2:
    a = 2;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
    goto Lc070c9;
Lc070ba:
    a = x;
    zero = a == 0;
    negative = a >> 15;
    a = a & (7);
    zero = a == 0;
    negative = a >> 15;
    if (zero) goto Lc070c3;
    y = 0;
    zero = y == 0;
    negative = y >> 15;
Lc070c3:
    a = 6;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
Lc070c9:
    a = y;
    zero = a == 0;
    negative = a >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
