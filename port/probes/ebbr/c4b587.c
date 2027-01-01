// SRC: $C4:B587 | ENTRY M=16 X=16 | DBR=$7E PBR=$C4
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c4b587(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 0;
    uint16_t negative = (out[2] >> 7) & 1;
    uint16_t overflow = (out[2] >> 6) & 1;
    uint32_t sum;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = (out[2] >> 1) & 1;
    x = out[3];
    zero = x == 0;
    negative = x >> 15;
    carry = 0;
    sum = (uint32_t)a + (out[3]) + carry;
    overflow = (~(a ^ (out[3])) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    negative = a >> 15;
    out[3] = a;
    a = x;
    zero = a == 0;
    negative = a >> 15;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6) | (negative << 7) | (zero << 1);
    return a;
}
