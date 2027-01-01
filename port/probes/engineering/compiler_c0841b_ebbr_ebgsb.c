#include <stdint.h>
uint16_t rule_c0841b(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    const uint32_t a=first, x=second, y=third, p=out[2];
    const uint32_t w0=out[3];
    const uint32_t w1=out[4];
    (void)a;
    (void)x;
    (void)y;
    (void)p;
    (void)w0;
    (void)w1;
    if (!(w0 & 16384u) || w1 == 1u) return 65535u;
    out[0]=(uint16_t)(x);
    out[1]=(uint16_t)(y);
    out[2]=(uint16_t)(((p & 65u) | (((w1 - 1u) >> 8u) & 128u)));
    out[3]=(uint16_t)(w0);
    out[4]=(uint16_t)((w1 - 1u));
    return (uint16_t)(16384u);
}
