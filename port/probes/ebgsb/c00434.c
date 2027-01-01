// SRC: $C0:0434 | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_c00434(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 1;
    uint16_t local_14;
    uint16_t local_2;
    uint16_t local_4;
    uint16_t overflow = 0;
    uint32_t sum;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = a == 0;
    local_2 = x;
    local_14 = a;
    zero = a == (local_2);
    carry = a >= (local_2);
    if (!zero) goto Lc0044a;
    a = local_2;
    zero = a == 0;
    goto Lc0047e;
Lc0044a:
    zero = a == (local_2);
    carry = a >= (local_2);
    if (!carry) goto Lc00466;
    if (zero) goto Lc00466;
    carry = 1;
    sum = (uint32_t)a + ((0xffffu ^ (local_2))) + carry;
    overflow = (~(a ^ ((0xffffu ^ (local_2)))) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    zero = a == (6);
    carry = a >= (6);
    if (!carry) goto Lc00462;
    if (zero) goto Lc00462;
    a = local_14;
    zero = a == 0;
    carry = 1;
    sum = (uint32_t)a + ((0xffffu ^ (6))) + carry;
    overflow = (~(a ^ ((0xffffu ^ (6)))) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    local_2 = a;
Lc00462:
    a = local_2;
    zero = a == 0;
    goto Lc0047e;
Lc00466:
    local_4 = a;
    a = local_2;
    zero = a == 0;
    carry = 1;
    sum = (uint32_t)a + ((0xffffu ^ (local_4))) + carry;
    overflow = (~(a ^ ((0xffffu ^ (local_4)))) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    zero = a == (6);
    carry = a >= (6);
    if (!carry) goto Lc0047c;
    if (zero) goto Lc0047c;
    a = local_14;
    zero = a == 0;
    carry = 0;
    sum = (uint32_t)a + (6) + carry;
    overflow = (~(a ^ (6)) & (a ^ sum) & 0x8000u) >> 15;
    carry = sum >> 16;
    a = (uint16_t)sum;
    zero = a == 0;
    local_2 = a;
Lc0047c:
    a = local_2;
    zero = a == 0;
Lc0047e:
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
