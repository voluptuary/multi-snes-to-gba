/* Hand decompilation of the patches' opening routines. All video, timing
 * and controller access is native GBA. No 65816 state or SNES bus. */
typedef unsigned short u16;
typedef unsigned int u32;
#define IO(n) (*(volatile u16 *)(0x04000000+(n)))
typedef struct {
    u16 fade_in,wait,mask,fade_out;
    u16 palette[128],map[1024],tiles[0x3c00];
} Picture;
extern const Picture pictures[2];

typedef struct { u16 held,pressed,repeat,delay; } Pad;

/* $C084A9..$C084DD, one controller. Preserve the patches' bit assignments. */
void update_pad(Pad *p,unsigned keys) {
    const unsigned held=((keys&1)<<7)|((keys&2)<<14)|((keys&4)<<11)|
        ((keys&8)<<9)|((keys&48)<<4)|((keys&64)<<5)|((keys&128)<<3)|
        ((keys&768)>>4);
    p->pressed=held&~p->held;
    if (held!=p->held) {
        p->repeat=p->pressed;
        p->delay=20;
    } else if (p->delay) {
        p->delay--;
        p->repeat=0;
    } else {
        p->repeat=held;
        p->delay=3;
    }
    p->held=held;
}

static void frame(void) {
    while (IO(6)>=160) {}
    while (IO(6)<160) {}
}

static void copy(u32 dst,const u16 *src,unsigned size) {
    volatile u32 *dma=(volatile u32 *)0x040000d4;
    dma[0]=(u32)src;
    dma[1]=dst;
    dma[2]=0x80000000|size;
    __asm__ volatile("nop\nnop" ::: "memory");
}

static void fade(unsigned duration,int out) {
    for (unsigned i=0;i<=duration;i++) {
        frame();
        IO(0x54)=16*(out ? i : duration-i)/duration;
    }
}

/* $F478C0 / $F38948. Return to the selector at the end of this test. */
void opening(unsigned game) {
    const Picture *pic=&pictures[game!=0];
    IO(0)=128;
    IO(4)=IO(0x200)=IO(0x84)=0;
    for (int i=0;i<4;i++) {
        IO(0xba+i*12)=0;
        IO(0x102+i*4)=0;
    }
    copy(0x06000000,pic->tiles,0x3c00);
    copy(0x06008000,pic->map,1024);
    copy(0x05000000,pic->palette,128);
    IO(8)=0x1080;
    IO(0x10)=8;
    IO(0x12)=32;
    IO(0x50)=0xe1;
    IO(0x54)=16;
    IO(0)=0x100;
    fade(pic->fade_in,0);
    Pad pad;
    pad.held=pad.delay=0;
    for (unsigned i=0;i<pic->wait;i++) frame();
    do {
        frame();
        update_pad(&pad,~IO(0x130)&1023);
    } while (!(pad.held&pic->mask));
    fade(pic->fade_out,1);
    IO(0)=128;
    IO(0x50)=IO(0x54)=0;
}
