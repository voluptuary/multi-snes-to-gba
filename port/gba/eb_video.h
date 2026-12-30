#ifndef EB_VIDEO_H
#define EB_VIDEO_H

#include <stdint.h>

/* Launcher, menu and scenes own the display and immediate DMA3 in turn.
 * Mode 4 staging is byte addressable; the display pages are not. */
#define IO(n) (*(volatile uint16_t *)(0x04000000u+(n)))
#define EB_PAGE_BUFFER ((uint8_t *)0x02020000)

static inline void eb_vblank(void)
{
    while (IO(6) >= 160) {}
    while (IO(6) < 160) {}
}

/* Forced blank drives the LCD white. While changing screens, hide the
 * layers and darken the backdrop too, even as palette entry zero changes. */
static inline void eb_blackout(void)
{
    IO(0x50) = 0xff;
    IO(0x54) = 16;
    IO(0) = 0;
}

static inline void dma3(uint32_t dest, const volatile void *src, uint32_t control)
{
    volatile uint32_t *dma = (volatile uint32_t *)0x040000d4;
    dma[0] = (uint32_t)src;
    dma[1] = dest;
    __asm__ volatile("" ::: "memory");
    dma[2] = 0x80000000u | control;
    __asm__ volatile("nop\nnop" ::: "memory");
}

static inline void copy16(uint32_t dest, const uint16_t *src, uint16_t count)
{
    if (count) dma3(dest, src, count);
}

static inline void fill16(uint32_t dest, uint16_t value, uint16_t count)
{
    /* Fixed-source Game Pak DMA still advances. Force the fill halfword
     * into stack RAM, even for compile-time constants. */
    volatile uint16_t span = value;
    if (count) dma3(dest, &span, 0x01000000u | count);
}

/* EBBR post-roll and battle fades round channels, unlike Onett. For
 * 0..472, n*4370 >> 16 exactly computes n/15 without division. */
static inline uint16_t rounded_color(uint16_t c, uint16_t level)
{
    uint32_t r = (((c & 31u)*level+7)*4370u) >> 16;
    uint32_t g = ((((c >> 5) & 31u)*level+7)*4370u) >> 16;
    uint32_t b = ((((c >> 10) & 31u)*level+7)*4370u) >> 16;
    return r | (g << 5) | (b << 10);
}

#endif
