// SRC: $C1:4049 | ENTRY M=16 X=16 | DBR=$7E PBR=$C1
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c14049(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    (void)first;
    uint16_t a = out[0] - 14;
    uint16_t carry = 1;
    uint16_t local_2;
    uint16_t negative = a >> 15;
    uint16_t overflow = 0;
    uint32_t sum;
    uint16_t x = second;
    uint16_t y = third;
    x = out[3];
    negative = x >> 15;
    x = x - 1;
    negative = x >> 15;
    out[3] = x;
    local_2 = x;
    a = 10;
    negative = a >> 15;
    carry = 0;
    sum = (uint32_t)a + ((0xffffu ^ (local_2))) + carry;
    overflow = (~(a ^ ((0xffffu ^ (local_2)))) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    negative = a >> 15;
    if (overflow) goto Lc14066;
    if (!negative) goto Lc1406e;
    goto Lc14068;
Lc14066:
    if (negative) goto Lc1406e;
Lc14068:
    a = 9;
    negative = a >> 15;
    out[3] = a;
Lc1406e:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
