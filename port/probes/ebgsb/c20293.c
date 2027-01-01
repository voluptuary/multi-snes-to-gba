// SRC: $C2:0293 | ENTRY M=8 X=16 | DBR=$7E PBR=$C2
// SRC: $C2:0293 | ENTRY M=16 X=16 | DBR=$7E PBR=$C2
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c20293(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    y = 33402;
    zero = y == 0;
    negative = y >> 15;
    x = 4;
    zero = x == 0;
    negative = x >> 15;
    a = 0;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
    out[4] = a;
    out[5] = a;
    out[6] = a;
    zero = x == (4);
    carry = x >= (4);
    negative = (uint16_t)(x - (4)) >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
