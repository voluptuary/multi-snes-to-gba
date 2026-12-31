/* Mode 4 double buffering for the cartridge swap. */
#include "cpu.h"
extern const u16 motion[];
#define REG(n) (*(volatile u16 *)(0x04000000+(n)))
extern const u8 menu_pcm[];

void silence(void) {
    REG(0x102)=REG(0x106)=REG(0x10a)=0;
    REG(0xc6)=0;
    REG(0x82)=0x0800;
    REG(0x84)=0;
}

void menu_audio(void) {
    silence();
    REG(0x84)=128;
    REG(0x82)=0x0b04;
    volatile u32 *dma1=(volatile u32 *)0x040000bc;
    dma1[0]=(u32)menu_pcm;
    dma1[1]=0x040000a0;
    dma1[2]=0xb6400004;
    REG(0x108)=REG(0x104)=0;
    REG(0x10a)=REG(0x106)=0x84;
    REG(0x100)=65536-1024;
    REG(0x102)=128;
}

static void sync_frame(void) {
    while (REG(6)>=160) {}
    while (REG(6)<160) {}
}

/* Short hardware UI clicks. The sweep falls away as the cartridge settles. */
static void click(unsigned frequency, unsigned length) {
    REG(0x84)=0x80;
    REG(0x80)=0x1177;
    REG(0x82)=(REG(0x82)&~3)|2;
    REG(0x60)=0x1b;
    REG(0x62)=0x6140|(64-length);
    REG(0x64)=0xc000|frequency;
}
static void show(unsigned frame) {
    const u16 *src=motion+19456*frame;
    unsigned page=(REG(0)^16)&16;
    volatile u32 *dest=(volatile u32 *)(page ? 0x0600a000 : 0x06000000);
    const u32 *data=(const u32 *)(src+256);
    for (unsigned i=0;i<9600;i++) dest[i]=data[i];
    sync_frame();
    for (unsigned i=0;i<256;i++) ((volatile u16 *)0x05000000)[i]=src[i];
    REG(0)=0x404|page;
}
void splash(void) {
    show(16);
    for (int i=0;i<80 && (REG(0x130)&9)==9;i++) sync_frame();
}
void swap(unsigned selected) {
    click(1760,12);
    REG(0)=128;
    for (int i=0;i<8;i++) show(8*selected+i);
    for (int i=7;i>=0;i--) show(8*(selected^1)+i);
}
void fade(void) {
    click(1880,23);
    REG(0x50)=0xbf;
    for (int i=0;i<=16;i++) {
        sync_frame();
        REG(0x54)=i;
    }
    REG(0)=128;
    REG(0x50)=0;
    REG(0x54)=0;
}
