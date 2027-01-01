#include <stdint.h>
uint16_t rule_c0b039(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)
{
    const uint32_t a=first, x=second, y=third, p=out[2];
    (void)a;
    (void)x;
    (void)y;
    (void)p;
    out[0]=(uint16_t)((x & 65535u));
    out[1]=(uint16_t)((y & 65535u));
    out[2]=(uint16_t)(((((p & 65u) | (x & 128u)) | (((uint32_t)((x & 255u) == 0u)) ? 2u : 0u)) & 195u));
    out[3]=(uint16_t)((a & 255u));
    out[4]=(uint16_t)((x & 255u));
    return (uint16_t)(((a & 65280u) | (x & 255u)));
}
