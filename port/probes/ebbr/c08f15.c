// SRC: $C0:8F15 | ENTRY M=8 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint32_t transfer_c08f15(volatile uint8_t *dst, uint16_t a, uint16_t count)
{
    uint16_t y = count;
    while (--y < 0x8000u) {
        dst[y] = (uint8_t)a;
    }
    return ((uint32_t)y << 16) | a;
}
