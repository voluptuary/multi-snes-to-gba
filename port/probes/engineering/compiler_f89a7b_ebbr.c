#include <stdint.h>
uint16_t rule_f89a7b(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    const uint32_t a=first, x=second, y=third, p=out[2];
    const uint32_t w0=out[3];
    (void)a;
    (void)x;
    (void)y;
    (void)p;
    (void)w0;
    out[0]=(uint16_t)(a);
    out[1]=(uint16_t)(y);
    out[2]=(uint16_t)(((p & 65u) | ((w0 & 128u) ? 128u : 2u)));
    out[3]=(uint16_t)(w0);
    return (uint16_t)(((w0 & 255u) | ((w0 & 128u) ? 65280u : 0u)));
}
