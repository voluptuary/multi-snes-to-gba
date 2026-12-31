/* Fast path for the three text backgrounds of SNES mode 1. GBA screen
 * blocks 29..31 hold the maps; character blocks 0..2 hold unique tiles.
 * OBJ uses the first 16 KiB of sprite memory. The remaining 16 KiB stores
 * the top quarter of SNES VRAM, so no sprite may cross that boundary. */
#define LCD(n) (*(volatile u16 *)(0x04000000+(n)))
extern void start_lines(const u16 *);
extern void stop_lines(void);
static unsigned tiled;
static u32 planar[256];
static u16 tile_slot[1024];
static u16 last_layout[6];
/* Each bit covers 1,024 SNES VRAM words (one screen map). */
static u32 changed_pages, used_pages[4];

static void init_tiles(void) {
    for (unsigned i=0;i<256;i++) {
        u32 row=0;
        for (unsigned b=0;b<8;b++) row|=((i>>(7-b))&1)<<(4*b);
        planar[i]=row;
    }
    tiled=0;
    changed_pages=~0u;
}

static void decode_tile(volatile u32 *dst,unsigned p,int small) {
    for (unsigned y=0;y<8;y++) {
        unsigned a=read_word(p+y), b=small ? 0 : read_word(p+y+8);
        dst[y]=planar[a&255]|(planar[a>>8]<<1)|(planar[b&255]<<2)|(planar[b>>8]<<3);
    }
}

static int background_tiles(unsigned bg) {
    unsigned layout=video_regs[7+bg];
    unsigned base=((video_regs[11+bg/2]>>(4*(bg&1)))&15)<<12;
    unsigned sx=(scroll[bg*2]+8)/8, sy=(scroll[bg*2+1]+1)/8;
    unsigned large=(video_regs[5]>>(4+bg))&1;
    unsigned used=0;
    u32 pages=0;
    volatile u32 *chars=(volatile u32 *)(0x06000000+bg*0x4000);
    volatile u16 *map=(volatile u16 *)(0x0600e800+bg*0x800);
    memset(tile_slot,0,sizeof tile_slot);
    for (unsigned y=0;y<29;y++) for (unsigned x=0;x<31;x++) {
        unsigned tx=sx+x, ty=sy+y;
        unsigned mx=tx>>large, my=ty>>large;
        unsigned block=((layout&1) && (mx&32)) ? 1 : 0;
        if ((layout&2) && (my&32)) block+=1+(layout&1);
        unsigned map_base=((layout&252)<<8)+block*1024;
        pages|=1u<<((map_base>>10)&31);
        unsigned entry=read_word(map_base+(my&31)*32+(mx&31));
        unsigned tile=entry&1023;
        if (large) tile=(tile+((tx^(entry>>14))&1)+16*((ty^(entry>>15))&1))&1023;
        if (!tile_slot[tile]) {
            if (used==512) return 0;
            unsigned address=base+tile*(bg==2 ? 8 : 16);
            pages|=1u<<((address>>10)&31);
            decode_tile(chars+8*used,address,bg==2);
            tile_slot[tile]=++used;
        }
        unsigned pal=(entry>>10)&7;
        map[y*32+x]=(tile_slot[tile]-1)|((entry>>4)&0xc00)|((bg==2 ? 8+pal : pal)<<12);
    }
    unsigned priority=bg==2 ? ((video_regs[5]&8) ? 0 : 3) : bg+1;
    LCD(8+2*bg)=priority|(bg<<2)|((29+bg)<<8);
    used_pages[bg]=pages;
    return 1;
}

static int object_tiles(void) {
    static const u8 size_bits[6][2]={{0,1},{0,2},{0,3},{1,2},{1,3},{2,3}};
    unsigned cfg=video_regs[1], used=0;
    if ((cfg>>5)>=6) return 0;
    volatile u16 *oam=(volatile u16 *)0x07000000;
    u32 pages=0;
    for (unsigned i=0;i<128;i++) {
        const u8 *obj=sprites+4*i;
        unsigned attr=obj[3], extra=sprites[512+i/4]>>(2*(i&3));
        unsigned size=size_bits[cfg>>5][(extra>>1)&1];
        int side=8<<size;
        int x=obj[0]-(extra&1)*256-8, y=obj[1];
        if (y>=224) y-=256;
        oam[i*4]=512;
        if (x>=240 || x+side<=0 || y>=224 || y+side<=0) continue;
        if (used+(1u<<(size*2))>512) return 0;
        unsigned base=(cfg&7)<<13;
        if (attr&1) base+=(((cfg>>3)&3)+1)*4096;
        oam[i*4]=256|((((y+side/2)*5+3)/7-side/2)&255);
        oam[i*4+1]=(x&511)|((attr>>6)<<9)|(size<<14);
        oam[i*4+2]=used|((3-((attr>>4)&3))<<10)|(((attr>>1)&7)<<12);
        for (unsigned v=0;v<(1u<<size);v++) for (unsigned u=0;u<(1u<<size);u++) {
            unsigned tile=((obj[2]+u)&15)|((obj[2]+v*16)&240);
            pages|=1u<<(((base+16*tile)>>10)&31);
            decode_tile((volatile u32 *)0x06010000+8*used++,base+16*tile,0);
        }
    }
    used_pages[3]=pages;
    for (unsigned i=0;i<4;i++) {
        oam[i*16+3]=(i&1) ? -256 : 256;
        oam[i*16+7]=oam[i*16+11]=0;
        oam[i*16+15]=(i&2) ? -358 : 358;
    }
    return 1;
}

static int render_tiles(int moved) {
    unsigned layers=video_regs[0x2c];
    for (unsigned bg=0;bg<3;bg++) if (layers&(1<<bg)) {
        if (!tiled || (changed_pages&used_pages[bg]) || changed_pages==~0u ||
            ((last_layout[2*bg]+8)>>3)!=((scroll[2*bg]+8)>>3) ||
            ((last_layout[2*bg+1]+1)>>3)!=((scroll[2*bg+1]+1)>>3)) {
            if (!background_tiles(bg)) return 0;
        }
    }
    if ((layers&16) && (!tiled || sprites_dirty || changed_pages==~0u ||
                        (changed_pages&used_pages[3])) && !object_tiles()) return 0;
    changed_pages=0;
    volatile u16 *colors=(volatile u16 *)0x05000000;
    for (unsigned i=0;i<128;i++) {
        colors[i]=palette[2*i]|palette[2*i+1]<<8;
        colors[256+i]=palette[256+2*i]|palette[257+2*i]<<8;
    }
    for (unsigned i=0;i<8;i++) for (unsigned n=0;n<4;n++)
        colors[128+16*i+n]=colors[4*i+n];
    if (!tiled || moved) start_lines(scroll);
    for (unsigned n=0;n<6;n++) last_layout[n]=scroll[n];
    LCD(0)=0x40|((layers&0x17)<<8);
    tiled=1;
    return 1;
}
