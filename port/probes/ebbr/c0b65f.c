// SRC: $C0:B65F | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c0b65f(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    y = x;
    zero = y == 0;
    negative = y >> 15;
    x = a;
    zero = x == 0;
    negative = x >> 15;
    out[6] = x;
    out[7] = y;
    a = 4;
    zero = a == 0;
    negative = a >> 15;
    out[8] = a;
    a = (a & 0xff00u) | ((1) & 255);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    out[5] = (out[5] & 0xff00u) | (a & 255);
    out[3] = x;
    out[4] = y;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
