// SRC: $C3:E4D4 | ENTRY M=8 X=16 | DBR=$7E PBR=$C3
// SRC: $C3:E4D4 | ENTRY M=16 X=16 | DBR=$7E PBR=$C3
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c3e4d4(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    a = (a & 0xff00u) | ((1) & 255);
    zero = (a & 255) == 0;
    negative = (a >> 7) & 1;
    out[3] = (out[3] & 0xff00u) | (a & 255);
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
