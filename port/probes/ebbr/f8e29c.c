// SRC: $F8:E29C | ENTRY M=16 X=16 | DBR=$7E PBR=$F8
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_f8e29c(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 1;
    uint16_t local_0;
    uint16_t overflow = 0;
    uint32_t sum;
    uint16_t x = second;
    uint16_t y = third;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    local_0 = a;
    a = x;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a & 1;
    a = a >> 1;
    carry = a >> 15;
    a = a << 1;
    carry = a >> 15;
    a = a << 1;
    carry = a >> 15;
    a = a << 1;
    carry = a >> 15;
    a = a << 1;
    carry = a >> 15;
    a = a << 1;
    carry = 0;
    sum = (uint32_t)a + (local_0) + carry;
    overflow = (~(a ^ (local_0)) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
