// SRC: $C1:AD0A | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c1ad0a(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    (void)first;
    uint16_t a = out[0] - 14;
    uint16_t carry = 1;
    uint16_t local_6;
    uint16_t local_8;
    uint16_t overflow = 0;
    uint16_t x = second;
    uint16_t y = third;
    a = out[5];
    local_6 = a;
    a = out[6];
    local_8 = a;
    a = local_6;
    out[3] = a;
    a = local_8;
    out[4] = a;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
