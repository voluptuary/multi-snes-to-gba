#include <stdint.h>
uint16_t rule_c01a86(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    const uint32_t a=first, x=second, y=third, p=out[2];
    (void)a;
    (void)x;
    (void)y;
    (void)p;
    out[0]=(uint16_t)(896u);
    out[1]=(uint16_t)(y);
    out[2]=(uint16_t)(((p & 64u) | 3u));
    for (uint16_t i=0; i<896u; ++i)
        ((volatile uint8_t *)(out+4))[i]=(uint8_t)(255u);
    return (uint16_t)((a | 255u));
}
