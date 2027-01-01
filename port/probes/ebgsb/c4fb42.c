// SRC: $C4:FB42 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c4fb42(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 1;
    uint16_t local_14;
    uint16_t overflow = 0;
    uint16_t x = second;
    uint16_t y = third;
    local_14 = a;
    a = 65535;
    out[3] = a;
    a = local_14;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
