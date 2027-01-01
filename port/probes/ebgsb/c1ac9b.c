// SRC: $C1:AC9B | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c1ac9b(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    a = 40151;
    zero = a == 0;
    negative = a >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
