// SRC: $EF:E6E2 | ENTRY M=16 X=16 | DBR=$7E PBR=$EF
// Isolated probe ABI
#include <stdint.h>
uint16_t leaf_efe6e2(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    uint16_t a = first;
    uint16_t carry = 1;
    uint16_t local_14;
    uint16_t overflow = 0;
    uint16_t x = second;
    uint16_t y = third;
    uint16_t zero = a == 0;
    local_14 = a;
    a = out[3];
    zero = a == 0;
    zero = a == (1);
    carry = a >= (1);
    if (!zero) goto Lefe704;
    a = local_14;
    zero = a == 0;
    zero = a == (10);
    carry = a >= (10);
    if (!carry) goto Lefe704;
    if (zero) goto Lefe704;
    a = 10;
    zero = a == 0;
    local_14 = a;
Lefe704:
    a = local_14;
    zero = a == 0;
    out[0] = x;
    out[1] = y;
    out[2] = carry | (overflow << 6);
    return a;
}
