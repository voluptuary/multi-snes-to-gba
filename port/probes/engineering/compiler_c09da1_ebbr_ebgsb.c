#include <stdint.h>
uint16_t rule_c09da1(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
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
    out[0]=(uint16_t)((x & 65535u));
    out[1]=(uint16_t)((y & 65535u));
    out[2]=(uint16_t)((p & 65u));
    out[3]=(uint16_t)(37947u);
    out[4]=(uint16_t)(192u);
    return (uint16_t)(192u);
}
