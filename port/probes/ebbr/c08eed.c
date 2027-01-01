// SRC: $C0:8EED | ENTRY M=16 X=16 | DBR=$7E PBR=$C0
// Isolated probe ABI
#include <stdint.h>
uint32_t transfer_c08eed(volatile uint8_t *dst, const volatile uint8_t *src, uint16_t count)
{
    uint16_t a = count;
    uint16_t y = count;
    while (--y < 0x8000u) {
        a = (uint16_t)((a & 0xff00u) | src[y]);
        dst[y] = (uint8_t)a;
    }
    return ((uint32_t)y << 16) | a;
}
