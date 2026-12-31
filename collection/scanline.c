/* GBA mode 0 does not have an affine transform. Step the three BG scroll
 * registers together at HBlank to fit 224 source lines into 160 LCD lines. */
#include "cpu.h"
#define IO(a) (*(volatile u16 *)(0x04000000+(a)))
static volatile u16 lines[161][6] __attribute__((aligned(4)));
static volatile u32 *const dma0=(volatile u32 *)0x040000b0;
static volatile u16 pending,previous;

/* The BIOS IRQ trampoline expects an ordinary ARM function. */
static void __attribute__((section(".iwram"))) refresh(void) {
    unsigned keys=~IO(0x130)&1023;
    pending|=keys&~previous;
    previous=keys;
    IO(0xba)=0;
    for (unsigned i=0;i<6;i++) IO(0x10+2*i)=lines[0][i];
    dma0[0]=(u32)&lines[1][0];
    dma0[1]=0x04000010;
    dma0[2]=0xa2600006; /* HBlank, repeat, destination reload, six halfwords */
    IO(0x202)=1;
}

void stop_lines(void) {
    IO(0x208)=0;
    IO(0x200)=0;
    IO(0xba)=0;
    IO(4)=0;
    pending=previous=0;
}

/* Preserve short button presses between slow emulated controller reads. */
unsigned take_keys(void) {
    unsigned enabled=IO(0x208);
    IO(0x208)=0;
    unsigned keys=pending|(~IO(0x130)&1023);
    pending=0;
    IO(0x208)=enabled;
    return keys;
}

void start_lines(const u16 *scroll) {
    for (unsigned y=0;y<=160;y++) {
        unsigned delta=(2*y+3)/5;
        for (unsigned bg=0;bg<3;bg++) {
            lines[y][2*bg]=(scroll[2*bg]+8)&7;
            lines[y][2*bg+1]=((scroll[2*bg+1]+1)&7)+delta;
        }
    }
    *(void (*volatile *)(void))0x03007ffc=refresh;
    IO(4)=8;
    IO(0x200)=1;
    IO(0x208)=1;
}
