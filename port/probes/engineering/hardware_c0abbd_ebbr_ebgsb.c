#include <stdint.h>
uint16_t rule_c0abbd(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    const uint32_t a=first, x=second, y=third, p=out[2];
    (void)a;
    (void)x;
    (void)y;
    (void)p;
    out[0]=(uint16_t)((x & 65535u));
    out[1]=(uint16_t)((y & 65535u));
    out[2]=(uint16_t)((p & 195u));
    out[3]=(uint16_t)((a & 255u));
    return (uint16_t)((a & 65535u));
}
