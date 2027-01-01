// SRC: $C0:DD53 | ENTRY M=8 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c0dd53(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t byte_0;
    uint16_t byte_14;
    uint16_t carry = 1;
    uint16_t overflow = 0;
    uint16_t x = second;
    uint16_t y = third;
    byte_0 = a & 255;
    a = (a & 0xff00u) | ((out[5]) & 255);
    byte_14 = a & 255;
    a = byte_0;
    a = a & (255);
    out[3] = a;
    a = byte_14;
    a = a & (255);
    out[4] = a;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
