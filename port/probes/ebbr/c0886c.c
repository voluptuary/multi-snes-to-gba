// SRC: $C0:886C | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c0886c(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = out[2] & 1;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    x = x & 255;
    y = y & 255;
    out[3] = (out[3] & 0xff00u) | (a & 255);
    { uint16_t view = (((out[3] >> 8) | ((out[4] & 255u) << 8)) & 0xff00u) | (x & 255); out[3] = (out[3] & 255u) | (view << 8); out[4] = (out[4] & 0xff00u) | (view >> 8); }
    out[4] = (out[4] & 0xff00u) | (x & 255);
    carry = (out[2] >> 0) & 1;
    overflow = (out[2] >> 6) & 1;
    negative = (out[2] >> 7) & 1;
    zero = (out[2] >> 1) & 1;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
