/* Runtime for the translated HiROM programs. */
#include "dispatch.h"
#include "snes.h"
#include <stddef.h>

void *memset(void *dest, int value, size_t count) {
    u8 *p = dest;
    while (count--) *p++ = value;
    return dest;
}
extern const u8 images[];
extern const u32 checkpoints[];
extern u32 __bss_start[], __bss_end[];
volatile u32 capture_request;
volatile u32 test_limit __attribute__((section(".not_cleared")));
const u8 *cart_rom;
u8 wram[0x20000] __attribute__((section(".ewram")));
u8 open_bus;
volatile u32 report[8];
void draw_report(void) {
    /* Three-by-five hexadecimal glyphs. A zero fault means no bad bus access. */
    static const u16 glyphs[16] = {
        075557,026227,071747,071717,055711,074717,074757,071111,
        075757,075717,025755,065656,074447,065556,074747,074744
    };
    volatile u16 *pixels = (volatile u16 *)0x06000000;
    for (unsigned field=0; field<2; field++) {
        u32 value = report[2+field*2];
        for (unsigned j=0; j<6; j++) {
            u16 glyph = glyphs[(value >> (20-4*j)) & 15];
            for (unsigned i=0; i<15; i++) {
                if (!(glyph & (1u<<(14-i)))) continue;
                unsigned x=56+field*80+j*8+(i%3)*2, y=121+(i/3)*2;
                unsigned p=y*240+x;
                pixels[p]=pixels[p+1]=pixels[p+240]=pixels[p+241]=0x7fff;
            }
        }
    }
}
Cpu cpu;
static u32 fault;
/* The GBA SRAM bus permits byte accesses only. Each cartridge gets 8 KiB.
 * Build-time captures and tests operate on a scratch copy. */
extern void cart_speed(void);
static unsigned speed_checked;
static u8 scratch[8192] __attribute__((section(".ewram")));
static volatile u8 *save;
static u32 multiplicand, dividend, quotient, product;
static u16 joy1;
static u32 last_apu_sync;
static u64 sound_clock;
static u32 sound_fraction;

static void sync_apu(void) {
    u32 elapsed=cpu.cyc-last_apu_sync;
    if (!elapsed) return;
    last_apu_sync=cpu.cyc;
#ifdef PORT_NO_DSP
    /* In silent builds keep port handshakes running, but avoid replaying
     * hundreds of frames of background audio after a long idle period. */
    if (elapsed>100000) elapsed=100000;
    /* 1025280/21477272 in 16.16 fixed point. */
    sound_fraction+=elapsed*3129u;
    sound_clock+=sound_fraction>>16;
    sound_fraction&=65535;
    apu_run_to(sound_clock);
#else
    sound_clock+=elapsed;
    apu_run(sound_clock);
#endif
}
extern const u16 *const *const lookup[];
static u8 nmitimen, nmi_flag;
enum { FRAME_CLOCKS = 1364*262-4, VBLANK = 1364*225 };
static u32 next_blank;
static u8 dma[128], video_regs[64], palette[512], sprites[544];
static u32 color_pos, sprite_pos, word_pos;
static u16 matrix[6];
static u8 matrix_latch;
static u16 scroll[8];
static u16 last_scroll[8];
static u8 scroll_latch, h_latch;
/* The mode 3 menu occupies the first 75 KiB of GBA VRAM. */
static u16 vram_low[0x6000] __attribute__((section(".ewram")));
static int tiles_dirty, palette_dirty, sprites_dirty;
static volatile u16 *framebuffer;
static u32 expand[16];
static u8 reverse_bits[256];
static u8 screen_x[256],screen_y[224];
static int cropped;
static u8 foreground[4800] __attribute__((section(".ewram")));
static unsigned priority_mask;
static u16 read_word(unsigned index) {
    index &= 0x7fff;
    return index<0x6000 ? vram_low[index] : ((volatile u16 *)0x06014000)[index-0x6000];
}

#include "tiles.h"

/* Convert each planar row to eight palette indexes in GBA pixel order. */
static void paint_row(unsigned tile, int x, int y, unsigned start, unsigned bpp, int flip) {
    if ((unsigned)y>=224 || x<=-8 || x>=256) return;
    unsigned line=cropped ? (unsigned)(y-32) : screen_y[y];
    if (line>=160) return;
    unsigned lo=read_word(tile), hi=bpp==4 ? read_word(tile+8) : 0;
    if (!(lo|hi)) return;
    volatile u16 *dest=framebuffer+line*120;
    for (int i=0;i<8;i++) {
        unsigned at=x+i;
        if (at>=256) continue;
        at=cropped ? at-8 : screen_x[at];
        if (at>=240) continue;
        unsigned shift=flip ? i : 7-i;
        unsigned l=lo>>shift, h=hi>>shift;
        unsigned color=(l&1)|((l>>7)&2)|((h&1)<<2)|((h>>5)&8);
        if (!color) continue;
        if (priority_mask) {
            unsigned byte=line*30+at/8, bit=1u<<(at&7);
            if (priority_mask==1) foreground[byte]|=bit;
            else if (foreground[byte]&bit) continue;
        }
        unsigned s=8*(at&1);
        dest[at/2]=(dest[at/2]&~(255<<s))|((start+color)<<s);
    }
}

static void layer(unsigned bg, unsigned high) {
    if (!(video_regs[0x2c] & (1<<bg))) return;
    unsigned layout=video_regs[7+bg];
    unsigned base=((video_regs[11+bg/2]>>(4*(bg&1)))&15)<<12;
    unsigned bpp=bg==2 ? 2 : 4;
    unsigned sx=scroll[bg*2], sy=scroll[bg*2+1]+1;
    unsigned large=(video_regs[5]>>(4+bg))&1;
    for (int y=0;y<29;y++) for (int x=0;x<33;x++) {
        unsigned tx=(sx/8+x), ty=(sy/8+y);
        unsigned mx=tx>>large, my=ty>>large;
        unsigned block=((layout&1) && (mx&32)) ? 1 : 0;
        if ((layout&2) && (my&32)) block+=1+(layout&1);
        unsigned entry=read_word(((layout&252)<<8)+block*1024+(my&31)*32+(mx&31));
        if (((entry>>13)&1)!=high) continue;
        unsigned tile=entry&1023;
        if (large) tile=(tile+((tx^(entry>>14))&1)+16*((ty^(entry>>15))&1))&1023;
        unsigned start=((entry>>10)&7)<<bpp;
        for (unsigned row=0; row<8; row++) {
            unsigned offset=base+tile*(4*bpp)+((entry&32768) ? 7-row : row);
            paint_row(offset,x*8-(int)(sx&7),y*8+row-(sy&7),start,bpp,entry&16384);
        }
    }
}

static void objects(unsigned priority) {
    if (!(video_regs[0x2c]&16)) return;
    static const u8 widths[8][2]={{8,16},{8,32},{8,64},{16,32},{16,64},{32,64},{16,32},{16,32}};
    unsigned cfg=video_regs[1];
    for (int i=127;i>=0;i--) {
        u8 *obj=sprites+i*4;
        unsigned attr=obj[3], extra=sprites[512+i/4]>>(2*(i&3));
        if (((attr>>4)&3)!=priority) continue;
        unsigned big=(extra>>1)&1;
        int w=widths[cfg>>5][big], h=w;
        if ((cfg>>5)==6 || ((cfg>>5)==7 && !big)) h=32;
        int x=obj[0]-(extra&1)*256, y=obj[1];
        if (y>=224) y-=256;
        if (x>=256 || x+w<=0 || y>=224 || y+h<=0) continue;
        unsigned base=(cfg&7)<<13;
        if (attr&1) base+=(((cfg>>3)&3)+1)*4096;
        for (int row=0;row<h;row++) for (int column=0;column<w;column+=8) {
            unsigned v=(attr&128) ? h-1-row : row;
            unsigned u=(attr&64) ? w-8-column : column;
            unsigned tile=((obj[2]+u/8)&15)|((obj[2]+(v/8)*16)&240);
            paint_row(base+tile*16+(v&7),x+column,y+row,128+((attr>>1)&7)*16,4,attr&64);
        }
    }
}

static void draw_mode1(void) {
    volatile u32 *screen=(volatile u32 *)framebuffer;
    for (unsigned i=0;i<9600;i++) screen[i]=0;
    layer(2,0);
    if (!(video_regs[5]&8)) layer(2,1);
    layer(1,0); layer(0,0);
    layer(1,1); layer(0,1);
    if (video_regs[5]&8) {
        memset(foreground,0,sizeof foreground);
        priority_mask=1;
        layer(2,1);
        priority_mask=0;
    }
}

/* 8bpp BG1 in SNES modes 3 and 4. Center the 240x160 window on the 256x224 picture. */
static void draw_background(void) {
    unsigned mode=video_regs[5]&7;
    if ((mode!=1 && mode!=3 && mode!=4) || (video_regs[0]&128)) return;
    int moved=0;
    if (mode==1) {
        for (unsigned n=0;n<6;n++) {
            if (last_scroll[n]!=scroll[n] && (video_regs[0x2c]&(1<<(n/2)))) moved=1;
            last_scroll[n]=scroll[n];
        }
    }
    if (!tiles_dirty && !palette_dirty && !sprites_dirty && !moved) return;
    if (mode==1 && render_tiles(moved)) {
        sprites_dirty=tiles_dirty=palette_dirty=0;
        return;
    }
    if (tiled || mode==1) {
        stop_lines();
        tiled=0;
        tiles_dirty=1;
    }
    volatile u16 *display=(volatile u16 *)0x4000000;
    volatile u16 *colors=(volatile u16 *)0x5000000;
    unsigned map=(video_regs[7]&0xfc)<<8;
    unsigned base=(video_regs[11]&15)<<12;
    /* Keep the expensive planar conversion in page 1. A moving cursor or
     * party sprite can then refresh page 0 without rebuilding all tiles. */
    framebuffer=(volatile u16 *)0x0600a000;
    cropped=mode!=1;
    if (mode==1 && tiles_dirty) {
        draw_mode1();
    } else if (tiles_dirty) {
        volatile u32 *pixels=(volatile u32 *)framebuffer;
        for (unsigned ty=0; ty<20; ty++) for (unsigned tx=0; tx<30; tx++) {
            unsigned entry=read_word(map+(ty+4)*32+tx+1);
            unsigned tile=base+(entry&1023)*32;
            for (unsigned row=0; row<8; row++) {
                unsigned pos=tile+((entry&32768) ? 7-row : row);
                unsigned left=0, right=0;
                for (unsigned i=0;i<4;i++) {
                    unsigned planes=read_word(pos+8*i);
                    if (!planes) continue;
                    unsigned a=planes&255, b=planes>>8;
                    if (entry&16384) { a=reverse_bits[a]; b=reverse_bits[b]; }
                    left|=(expand[a>>4]|(expand[b>>4]<<1))<<(2*i);
                    right|=(expand[a&15]|(expand[b&15]<<1))<<(2*i);
                }
                unsigned dst=(ty*8+row)*60+tx*2;
                pixels[dst]=left;
                pixels[dst+1]=right;
            }
        }
    }
    if (tiles_dirty || sprites_dirty) {
        framebuffer=(volatile u16 *)0x06000000;
        volatile u32 *dma3=(volatile u32 *)0x040000d4;
        dma3[0]=0x0600a000;
        dma3[1]=0x06000000;
        dma3[2]=0x84000000|9600;
        __asm__ volatile("nop\nnop" ::: "memory");
        priority_mask=(mode==1 && (video_regs[5]&8)) ? 2 : 0;
        for (unsigned priority=0;priority<4;priority++) objects(priority);
        priority_mask=0;
    }
    for (unsigned i=0; i<256; i++) colors[i]=palette[2*i] | palette[2*i+1]<<8;
    *display=0x404;
    sprites_dirty=tiles_dirty=palette_dirty=0;
}

static void video_write(u32 reg, u8 value) {
    if ((reg==1 || reg==5 || (reg>=7 && reg<=12) || reg==0x2c) && video_regs[reg]!=value) {
        tiles_dirty=1;
        changed_pages=~0u;
    }
    if (reg>=13 && reg<=20) {
        unsigned n=reg-13;
        unsigned low=(n&1) ? scroll_latch : (scroll_latch&248)|(h_latch&7);
        u16 pos=(value<<8)|low;
        scroll[n]=pos;
        scroll_latch=value;
        if (!(n&1)) h_latch=value;
    }
    video_regs[reg] = value;
    if (reg>=0x1b && reg<=0x20) matrix[reg-0x1b]=(value<<8)|matrix_latch;
    if ((reg>=0x1b && reg<=0x20) || reg==0x0d || reg==0x0e) matrix_latch=value;
    switch (reg) {
    case 2: case 3: sprite_pos = (video_regs[2] | (video_regs[3]&1)<<8)*2; break;
    case 4: {
        unsigned index=sprite_pos<512 ? sprite_pos : 512+(sprite_pos&31);
        if (sprites[index]!=value && (video_regs[0x2c]&16)) sprites_dirty=1;
        sprites[index] = value;
        sprite_pos = (sprite_pos+1)&1023;
        break;
    }
    case 0x16: case 0x17: word_pos=video_regs[0x16] | video_regs[0x17]<<8; break;
    case 0x18: case 0x19: {
        unsigned index = word_pos & 0x7fff;
        unsigned mode = video_regs[0x15];
        unsigned rotation = (mode >> 2)&3;
        if (rotation) {
            unsigned bits = rotation + 4, mask = (8u<<bits)-1;
            index = (index & ~mask) | ((index << 3)&mask) | ((index >> bits)&7);
        }
        volatile u16 *dst = index<0x6000 ? vram_low+index :
                            (volatile u16 *)0x06014000 + (index-0x6000);
        unsigned old=*dst;
        unsigned new_value=(reg&1) ? (old&255)|(value<<8) : (old&0xff00)|value;
        if (old!=new_value) {
            *dst=new_value;
            changed_pages|=1u<<(index>>10);
            tiles_dirty=1;
        }
        if ((reg&1)==(mode>>7)) word_pos += (mode&2) ? 128 : (mode&1) ? 32 : 1;
        break;
    }
    case 0x21: color_pos = value*2; break;
    case 0x22: palette[color_pos++ & 511] = value; palette_dirty=1; break;
    }
}

/* Common linear DMA paths. Leave bank wrapping, remapping and unusual
 * address increments to the register-by-register implementation. */
static int linear_dma(const u8 *d, unsigned addr, unsigned size) {
    if ((d[0]&0x18) || addr+size>65536) return 0;
    const u8 *src;
    unsigned bank=d[4];
    if ((bank&254)==0x7e) src=wram+((bank&1)<<16)+addr;
    else if ((bank&64) || addr>=0x8000) src=cart_rom+((bank&63)<<16)+addr;
    else if (addr+size<=8192) src=wram+addr;
    else return 0;
    unsigned type=d[0]&7;
    if ((type==0 || type==2 || type==6) && d[1]==4 && sprite_pos+size<=544) {
        for (unsigned i=0;i<size;i++) {
            if (sprites[sprite_pos+i]!=src[i]) sprites_dirty=1;
            sprites[sprite_pos+i]=src[i];
        }
        sprite_pos+=size;
    } else if ((type==0 || type==2 || type==6) && d[1]==0x22 && (color_pos&511)+size<=512) {
        for (unsigned i=0;i<size;i++) palette[(color_pos&511)+i]=src[i];
        color_pos+=size;
        palette_dirty=1;
    } else if ((type==1 || type==5) && d[1]==0x18 && video_regs[0x15]==128 &&
               !(size&1) && (word_pos&0x7fff)+size/2<=0x6000) {
        u16 *dst=vram_low+(word_pos&0x7fff);
        for (unsigned i=0;i<size;i+=2) {
            unsigned v=src[i]|src[i+1]<<8;
            if (*dst!=v) {
                *dst=v;
                changed_pages|=1u<<(((word_pos+i/2)>>10)&31);
                tiles_dirty=1;
            }
            dst++;
        }
        word_pos+=size/2;
        video_regs[0x18]=src[size-2];
    } else return 0;
    video_regs[d[1]+(d[1]==0x18)]=src[size-1];
    return 1;
}

static void transfer(u8 mask) {
    static const u8 offsets[8][4] = {
        {0,0,0,0},{0,1,0,1},{0,0,0,0},{0,0,1,1},
        {0,1,2,3},{0,1,0,1},{0,0,0,0},{0,0,1,1}
    };
    for (unsigned ch=0; ch<8; ch++) {
        if (!(mask & (1<<ch))) continue;
        u8 *d = dma+16*ch;
        if (d[0]&128) { fault=0x4300+16*ch; return; }
        u16 addr=d[2] | d[3]<<8;
        unsigned size=d[5] | d[6]<<8;
        if (!size) size=65536;
        report[5]=(d[4]<<16)|addr;
        report[6]=size;
        report[7]=d[0]|d[1]<<8;
        if (linear_dma(d,addr,size)) addr+=size;
        else for (unsigned i=0; i<size; i++) {
            unsigned reg=(d[1]+offsets[d[0]&7][i&3])&255;
            if (reg>0x33) { fault=0x2100+reg; return; }
            video_write(reg,mem_read((d[4]<<16)|addr));
            if (!(d[0]&8)) addr += (d[0]&16) ? -1 : 1;
        }
        cpu.cyc += 8*(size+1);
        d[2]=addr; d[3]=addr>>8; d[5]=d[6]=0;
    }
}

extern unsigned take_keys(void);
static u16 read_pad(void) {
    unsigned keys = take_keys();
    static const u16 buttons[] = {0x80,0x8000,0x2000,0x1000,0x100,0x200,0x800,0x400,0x10,0x20};
    unsigned pad = 0;
    if ((keys & 256) && (keys & 3)) {
        if (keys & 1) pad |= 0x40;
        if (keys & 2) pad |= 0x4000;
        keys &= ~259u;
    }
    for (unsigned i=0; i<10; i++)
        if (keys & (1u<<i)) pad |= buttons[i];
    return pad;
}

void test_controls(void) {
    volatile u16 *screen = (volatile u16 *)0x06000000;
    unsigned prev = 0xffff;
    for (;;) {
        unsigned pad = read_pad();
        if ((pad & 0x3000) == 0x3000) return;
        if (pad == prev) continue;
        prev = pad;
        for (unsigned i=0; i<12; i++) {
            unsigned pos = (95 + (i/6)*26)*240 + (i%6)*40 + 6;
            u16 color = (pad & (0x8000 >> i)) ? 0x73ad : 0x34c7;
            for (unsigned x=0; x<28; x++)
                screen[pos+x] = screen[pos+x+240] = color;
        }
    }
}

static int is_save(u32 a) {
    return (a & 0x60e000) == 0x206000;
}

u32 mem_read(u32 a) {
    a &= 0xffffff;
    if ((a >> 17) == 0x3f) return wram[a & 0x1ffff];
    if (is_save(a)) return save[a & 8191];
    if (a & 0x408000) return cart_rom[a & 0x3fffff];
    if ((a & 65535) < 8192) return wram[a & 8191];
    if ((a & 0xfffc) == 0x2140) {
        sync_apu();
        return apu_read(a & 3);
    }
    switch (a & 65535) {
    case 0x2134: case 0x2135: case 0x2136: {
        u32 result=(s16)matrix[0]*(int8_t)(matrix[1]>>8);
        return (result >> (8*((a&65535)-0x2134)))&255;
    }
    case 0x4210: {
        u8 result = nmi_flag | 2;
        nmi_flag=0;
        return result;
    }
    case 0x4212: {
        u32 t=cpu.cyc%FRAME_CLOCKS;
        return (t>=VBLANK ? 128 : 0) | (t%1364>=1096 ? 64 : 0) |
               ((nmitimen&1) && t>=VBLANK && t<VBLANK+4224);
    }
    case 0x213f: return 3; /* NTSC PPU2, revision 3, non-interlaced */
    case 0x4218: joy1 = read_pad(); return joy1 & 255;
    case 0x4219: return joy1 >> 8;
    case 0x421a: case 0x421b: return 0; /* no second controller */
    case 0x4214: return quotient & 255;
    case 0x4215: return quotient >> 8;
    case 0x4216: return product & 255;
    case 0x4217: return product >> 8;
    }
    if (!fault) fault = a;
    return 0;
}
u32 mem_read16(u32 a) {
    u32 lo = mem_read(a);
    return lo | mem_read(a+1) << 8;
}
void mem_write(u32 a, u32 v) {
    u32 reg = a & 65535;
    if ((a >> 17) == 0x3f) wram[a & 0x1ffff] = v;
    else if (is_save(a)) save[a & 8191] = (u8)v;
    else if (a & 0x408000) return; /* writes to cartridge ROM */
    else if (!(a & 0x400000) && reg < 8192) wram[reg] = v;
    else if (reg==0x4200) nmitimen=v;
    else if (reg==0x420b) transfer(v);
    else if (reg>=0x4300 && reg<0x4380) dma[reg-0x4300]=v;
    else if (reg>=0x2100 && reg<=0x2133) video_write(reg-0x2100,v);
    else if ((reg & 0xfffc) == 0x2140) {
        sync_apu();
        apu_write(reg & 3,v);
    }
    else if (reg == 0x4202) multiplicand = v & 255;
    else if (reg == 0x4203) product = multiplicand * (v & 255);
    else if (reg == 0x4204) dividend = (dividend & 0xff00) | (v & 255);
    else if (reg == 0x4205) dividend = (dividend & 255) | ((v & 255) << 8);
    else if (reg == 0x4206) {
        quotient = 0;
        product = dividend;
        for (int bit=15; bit>=0; bit--) {
            u32 part = (v & 255) << bit;
            if (product >= part) {
                product -= part;
                quotient |= 1u << bit;
            }
        }
    }
    /* Remaining reset writes to CPU control registers. */
    else if ((reg < 0x2100 || reg > 0x2133) && (reg < 0x4200 || reg > 0x420d))
        if (!fault) fault = a;
}
void mem_write16(u32 a, u32 v) {
    mem_write(a,v);
    mem_write(a+1,v>>8);
}
void unsupported(Cpu *c,u32 pc) { fault = pc; }
static void push(u8 value) { mem_write(cpu.S,value); cpu.S=(cpu.S-1)&65535; }
static u8 pull(void) { cpu.S=(cpu.S+1)&65535; return mem_read(cpu.S); }
static void vblank(void) {
    draw_background();
    next_blank+=FRAME_CLOCKS;
    nmi_flag=128;
    if (!(nmitimen&128)) return;
    push(cpu.pc>>16); push(cpu.pc>>8); push(cpu.pc);
    push(cpu.N<<7 | cpu.V<<6 | cpu.mx<<4 | cpu.I<<2 | (!cpu.Z)<<1 | cpu.CF);
    cpu.I=1;
    cpu.pc=mem_read16(0xffea);
    cpu.cyc+=60;
}
void return_from_interrupt(Cpu *c) {
    u8 p=pull();
    c->N=p>>7; c->V=(p>>6)&1; c->mx=(p>>4)&3;
    c->I=(p>>2)&1; c->Z=!(p&2); c->CF=p&1;
    if (c->mx&1) { c->X&=255; c->Y&=255; }
    c->pc=pull(); c->pc|=pull()<<8; c->pc|=pull()<<16;
}
int block_move(Cpu *c,u32 banks,int up) {
    u32 mask = (c->mx & 1) ? 255 : 65535;
    c->DB = (banks & 255) << 16;
    do {
        mem_write(c->DB | c->Y, mem_read((banks >> 8 << 16) | c->X));
        c->X = (c->X + (up ? 1 : -1)) & mask;
        c->Y = (c->Y + (up ? 1 : -1)) & mask;
        c->A = (c->A-1) & 65535;
        c->cyc += 52;
    } while (!fault && c->A != 65535);
    return 0;
}

/* The hot inner loops below are shared by both verified patches. Keep the
 * machine-visible results, including scratch RAM and the final carry bit. */
static void divide_loop(void) {
    u32 data=mem_read16(cpu.DB+0xb0), divisor=mem_read16(cpu.DB+0xb2);
    do {
        data=(data<<1)|cpu.CF;
        cpu.A=(cpu.A<<1)|(data>>16);
        data&=65535;
        cpu.CF=cpu.A>=divisor;
        if (cpu.CF) cpu.A-=divisor;
        cpu.cyc+=cpu.CF ? 198 : 164;
    } while (--cpu.Y);
    mem_write16(cpu.DB+0xb0,data);
    cpu.Z=cpu.N=0;
    cpu.pc=0xc09176;
}

#ifdef PORT_NO_DSP
extern int apu_upload(const u8 *src, u32 size);
static int upload_block(void) {
    unsigned p=mem_read16(0xc6) | (wram[0xc8]<<16);
    p=(p+cpu.Y)&0xffffff;
    const u8 *data;
    if ((p>>17)==0x3f && (p&0x1ffff)+cpu.X<=0x20000) data=wram+(p&0x1ffff);
    else if (p>=0xc00000 && p+cpu.X<=0x1000000) data=cart_rom+(p&0x3fffff);
    else return 0;
    if (!apu_upload(data,cpu.X)) return 0;
    cpu.A=(data[cpu.X-1]<<8)|((cpu.X-1)&255);
    cpu.Y=(cpu.Y+cpu.X)&65535;
    cpu.X=0;
    cpu.CF=1;
    cpu.N=cpu.Z=0;
    cpu.pc=0xc0ab5b;
    return 1;
}
#endif

static void palette_loop(void) {
    u16 *ram=(u16 *)(void *)(wram+0x10000);
    for (;cpu.X<512;cpu.X+=2) {
        unsigned color=0;
        for (unsigned channel=0;channel<3;channel++) {
            unsigned k=256*(channel+1)+cpu.X/2;
            u16 sum=ram[k+768]+ram[k];
            ram[k+768]=sum;
            unsigned level=(sum&0x8000) ? 0 : (sum>>8)&31;
            if ((sum&0x8000) || level==31) {
                /* The blue underflow path in the original writes $7F0400. */
                ram[(channel==2 && (sum&0x8000)) ? k-256 : k]=0;
            }
            if (channel==2) mem_write16(cpu.D,color);
            color|=level<<(5*channel);
        }
        mem_write16(cpu.DB+0x200+cpu.X,color);
        cpu.A=color;
        cpu.cyc+=1220;
    }
    cpu.CF=1;
    cpu.N=cpu.Z=0;
    cpu.pc=0xc42794;
}
/* Keep the emulated machine state only: no ARM stack, pointers into a host
 * process, or state from a different link. Never overwrite another game's saves. */
static unsigned restore(unsigned game) {
    const u32 *state=checkpoints+game*(1+(0x40000+0x7500+0x4000)/4);
    unsigned count=*state++;
    if (!count || capture_request) return 0;
    for (unsigned i=0; i<0x40000/4; i++) {
        volatile u32 *dest=(volatile u32 *)0x02000000+i;
        *dest=state[i];
    }
    state+=0x40000/4;
    for (u32 *p=__bss_start; p<__bss_end; p++)
        *(volatile u32 *)p=state[((u32)p-0x03000000)/4];
    state+=0x7500/4;
    for (unsigned i=0; i<0x4000/4; i++) ((volatile u32 *)0x06014000)[i]=state[i];
    capture_request=0;
    report[0]=0;
    tiles_dirty=palette_dirty=1;
    return count;
}

int probe(unsigned game) {
    if (!speed_checked) {
        cart_speed();
        speed_checked=1;
    }
    const Map *map = &games[game];
    cart_rom = images + (game << 22);
    save = scratch;
    memset(scratch,0,sizeof scratch);
    joy1 = 0;
    multiplicand = dividend = quotient = product = 0;
    for (unsigned i=0; i<sizeof wram; i++) wram[i]=0;
    for (unsigned i=0; i<sizeof cpu; i++) ((u8 *)&cpu)[i]=0;
    cpu.S=511; cpu.mx=3; cpu.I=1;
    apu_reset();
    last_apu_sync=sound_fraction=sound_clock=0;
    nmitimen=nmi_flag=0;
    next_blank=VBLANK;
    memset(dma,0,sizeof dma);
    memset(video_regs,0,sizeof video_regs);
    init_tiles();
    memset(matrix,0,sizeof matrix);
    for (unsigned x=0;x<256;x++) {
        unsigned b=0;
        for (unsigned i=0;i<8;i++) b|=((x>>i)&1)<<(7-i);
        reverse_bits[x]=b;
        if (x<16) expand[x]=((x&1)<<24)|((x&2)<<15)|((x&4)<<6)|(x>>3);
    }
    memset(scroll,0,sizeof scroll);
    memset(last_scroll,0,sizeof last_scroll);
    memset(screen_x,255,sizeof screen_x);
    memset(screen_y,255,sizeof screen_y);
    for (unsigned i=0;i<240;i++) screen_x[(i*16+8)/15]=i;
    for (unsigned i=0;i<160;i++) screen_y[(i*7+3)/5]=i;
    scroll_latch=h_latch=0;
    matrix_latch=0;
    memset(palette,0,sizeof palette);
    memset(sprites,0,sizeof sprites);
    memset(vram_low,0,sizeof vram_low);
    for (unsigned i=0; i<8192; i++) ((volatile u16 *)0x06014000)[i]=0;
    color_pos=sprite_pos=word_pos=0;
    tiles_dirty=palette_dirty=1;
    fault=0;
    cpu.pc=mem_read16(0xfffc);
    report[0]=0;
    report[1]=game;
    report[5]=report[6]=report[7]=0;
    unsigned limit=test_limit;
    unsigned initial=restore(game);
    test_limit=limit;
    if (!capture_request && !limit) save=(volatile u8 *)(0x0e000000+game*8192);
    for (unsigned count=initial; !limit || count<limit; count++) {
        if (!(count&255) && !(*(volatile u16 *)0x04000130 & 0x30c)) {
            stop_lines();
            return 0;
        }
        if (cpu.cyc>=FRAME_CLOCKS*8000u && next_blank>=FRAME_CLOCKS*8000u) {
            cpu.cyc-=FRAME_CLOCKS*8000u;
            next_blank-=FRAME_CLOCKS*8000u;
            last_apu_sync-=FRAME_CLOCKS*8000u;
        }
        if (capture_request && cpu.pc==(game ? 0xf389aa : 0xf47922)) {
            report[3]=count;
            report[0]=2;
            while (capture_request) {}
            report[0]=0;
        }
        /* The two polling loops have no side effects while the NMI flag is clear. */
        if ((cpu.pc==0xc0875f || cpu.pc==0xc0874e) && !wram[0x2b] &&
            (nmitimen&128) && cpu.cyc<next_blank) cpu.cyc=next_blank;
        if (cpu.pc==0xc08498 && (nmitimen&1)) {
            unsigned pos=cpu.cyc%FRAME_CLOCKS;
            if (pos>=VBLANK && pos<VBLANK+4224) cpu.cyc+=VBLANK+4224-pos;
        }
        if (cpu.cyc>=next_blank) vblank();
        u32 p=cpu.pc & 0x3fffff;
        report[2]=cpu.pc;
        report[3]=count;
#ifdef PORT_NO_DSP
        if (cpu.pc==0xc0ab39 && cpu.mx==2 && cpu.D==0 && upload_block()) continue;
#endif
        if (cpu.pc==0xc09167 && !cpu.mx && cpu.Y==16 && !cpu.A) {
            divide_loop();
            continue;
        }
        if (cpu.pc==0xc426fb && !cpu.mx && !cpu.X) {
            palette_loop();
            continue;
        }
        const u16 *page=lookup[game][p>>8];
        unsigned index=page ? page[p&255] : 0;
        const Block *block=index ? map->blocks+index-1 : 0;
        if (block && (block->addr&0xffffff)==cpu.pc &&
            !(((block->addr>>24)^cpu.mx)&(block->addr>>26))) {
            block->run(&cpu);
        } else {
            interpret(&cpu);
        }
        if (fault) break;
    }
    report[4]=fault;
    report[0]=1;
    stop_lines();
    return 1;
}
