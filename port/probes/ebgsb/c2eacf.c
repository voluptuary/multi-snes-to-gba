// SRC: $C2:EACF | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c2eacf(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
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
    a = a & (255);
    zero = a == 0;
    negative = a >> 15;
    if (!zero) goto Lc2eae1;
    a = out[4];
    zero = a == 0;
    negative = a >> 15;
    a = a & (255);
    zero = a == 0;
    negative = a >> 15;
    if (zero) goto Lc2eae6;
Lc2eae1:
    a = 1;
    zero = a == 0;
    negative = a >> 15;
    goto Lc2eae9;
Lc2eae6:
    a = 0;
    zero = a == 0;
    negative = a >> 15;
Lc2eae9:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
