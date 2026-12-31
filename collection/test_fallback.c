/* CPU-only tests for interpreter transfers into and out of untraced code. */
#include <assert.h>
#include "dispatch.h"
u8 wram[0x20000], open_bus;
static u8 bytes[65536];
u32 mem_read(u32 address) { return address<8192 ? wram[address] : bytes[address & 65535]; }
u32 mem_read16(u32 a) { return mem_read(a) | mem_read(a+1)<<8; }
void mem_write(u32 a,u32 v) { if (a<8192) wram[a]=v; else bytes[a & 65535] = v; }
void mem_write16(u32 a,u32 v) { mem_write(a,v); mem_write(a+1,v>>8); }
void unsupported(Cpu *c,u32 pc) { assert(0); }
void return_from_interrupt(Cpu *c) { assert(0); }
int block_move(Cpu *c,u32 banks,int up) { assert(0); return 0; }

int main(void) {
    Cpu c = {.pc=0x809000,.S=0x1fff,.mx=3};
    /* REP #$30; LDA #$7fff; CLC; ADC #1; SEP #$20; LDA #$ad; JSL $c08000 */
    const u8 program[] = {0xc2,0x30,0xa9,0xff,0x7f,0x18,0x69,1,0,0xe2,0x20,
                          0xa9,0xad,0x22,0,0x80,0xc0,0xd0,0xfc};
    for (unsigned i=0;i<sizeof program;i++) bytes[0x9000+i]=program[i];
    for (int i=0;i<4;i++) interpret(&c);
    assert(c.A==0x8000 && c.N && c.V && !c.CF && c.mx==0);
    interpret(&c);
    interpret(&c);
    assert(c.A==0x80ad && c.mx==2);
    interpret(&c);
    assert(c.pc==0xc08000 && c.S==0x1ffc);
    bytes[0x8000]=0x6b;
    interpret(&c);
    assert(c.pc==0x809011 && c.S==0x1fff);
    interpret(&c);
    assert(c.pc==0x80900f);
    c.pc=0x809500;
    bytes[0x9500]=0xfc; /* JSR ($9558,X) */
    mem_write16(0x9558,0x9999);
    mem_write16(0x9501,0x9558);
    interpret(&c);
    assert(c.pc==0x809999);
    bytes[0x9999]=0x60;
    interpret(&c);
    assert(c.pc==0x809503);
    return 0;
}
