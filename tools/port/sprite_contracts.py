"""Isolated double-buffer construction. No OAM submission or linked claims."""
from dataclasses import dataclass
from hashlib import sha256

from tools.port.native_leaf import UnsupportedLeaf
from tools.port.window_calls import Plan


# The two supplied patches share these complete instruction spans. The
# initializer falls through to the publisher; the two clear paths return
# separately. Require the same call boundaries as the profile decoder.
CLEAR, INIT, PUBLISH, DRAIN, EMIT = 0xc088b1, 0xc08b19, 0xc08b26, 0xc08b8e, 0xc08cd5
SPANS = {
    CLEAR: (616, "d0bec332863811919719e16570ac88dbfea6237f3cdc114278049b930e3e70ce"),
    INIT: (13, "30d3844e3a2e85ba19427d29f58ee52495e4849faf759ae2e731cf7ca961d90b"),
    PUBLISH: (104, "e9805a50df5190a7c7f29a6369f5d9884cf31efbb6cf343c61827381006cf968"),
    DRAIN: (197, "98bb822fe496e313540cd9f110b5cef7db8fee0f5be78aaad29e1fa58039f45a"),
    EMIT: (164, "4980f4a46d13f495f2960ddd8f7205dcabe677b2d61dd9e97cec521b5ac239a5"),
}
KINDS = {CLEAR:"sprite_clear", INIT:"sprite_init", PUBLISH:"sprite_publish",
         DRAIN:"sprite_drain", EMIT:"sprite_emit"}
COUNTS = tuple(0x2504+i*258 for i in range(4))
SLOTS = (*range(0,162,2), *range(0x500,0x722,2), *range(0x800,0xa22,2),
         0x2402, *COUNTS, *(base-256+k*64 for base in COUNTS for k in range(4)),
         *range(0x3000,0x3040,2))


@dataclass(frozen=True)
class SpritePlan(Plan):
    def sample(self,n,a,x,inputs):
        w = list(inputs)
        row = n//16
        mode = 1+row%2
        base = 0x500 if mode == 1 else 0x800
        def put(addr, value):
            w[self.slots.index(addr)] = value
        put(46,mode)
        put(0x2402,(row//2)%5)
        # The first three pointers are odd words. Keep both neighbors.
        start = (0,4,8,12,496,508,512)[row//2%7]
        cursor = base+start
        put(2, (w[1]&255) | ((cursor&255)<<8))
        put(4, (cursor>>8))
        put(6, (base+512)>>8 | ((start//16)<<8))
        put(8, (base+512)>>8 | (126<<8))
        put(10, 126<<8 | (128>>(start//4%4*2)))
        for k,count in enumerate(COUNTS):
            put(count,2 if (row//2 >> k)&1 else 0)
            for j,value in enumerate((0x3000, (n+16*k)%512, (n+64*k)%256, 126)):
                put(count-256+j*64,value)
        data = bytearray(64)
        length = 1+row%6
        for k in range(length):
            data[k*5:k*5+5] = bytes(((n+k*7)%128, n&255, k, (n+57*k)&255,
                                      (128 if k==length-1 else 0) | (k&1)))
        if row&8:
            data[0:3] = bytes((128,0x20,0x30))
            data[32:32+5*length] = data[0:5*length]
            data[32] = 255
        pos = self.slots.index(0x3000)
        w[pos:] = [data[i]|data[i+1]<<8 for i in range(0,64,2)]
        if self.kind == "sprite_emit":
            a, x = 0x3000, (0,1,255,256,65535)[row%5]
        return a,x,tuple(w)

    def invalid(self):
        _, _, good = self.sample(32,0,0,[0]*len(self.slots))
        if self.kind == "sprite_clear":
            return
        if self.kind == "sprite_emit":
            yield 0x3040,0,good
        if self.kind in ("sprite_init","sprite_publish"):
            yield 0,0,good[:23]+(3,)+good[24:]
        if self.kind in ("sprite_publish","sprite_drain"):
            j = self.slots.index(COUNTS[-1])
            yield 0,0,good[:j]+(4,)+good[j+1:]
        if self.kind in ("sprite_publish","sprite_drain","sprite_emit"):
            # Self-referencing list, including after a private frame write.
            yield 0x3000,0,good[:-32]+(128,0x30)+(0,)*30


def recognize(calls,address,size,edges):
    spans = {EMIT:[EMIT], DRAIN:[DRAIN,EMIT], PUBLISH:[PUBLISH,DRAIN,EMIT],
             INIT:[INIT,CLEAR,PUBLISH,DRAIN,EMIT], CLEAR:[CLEAR]}[address]
    extent = SPANS[address][0]+(SPANS[PUBLISH][0] if address == INIT else 0)
    if extent != size:
        raise UnsupportedLeaf("sprite extent")
    code, sites = [], []
    for start in spans:
        length,digest = SPANS[start]
        pos = start-0xc00000
        abi = {("JSR" if start == DRAIN else "JSL",False,False)}
        if start in (PUBLISH,CLEAR):
            abi.add(("JSL",start==CLEAR,start==PUBLISH))
        if calls.contracts[start] != abi or sha256(calls.image[pos:pos+length]).hexdigest()!=digest:
            raise UnsupportedLeaf("sprite span or ABI")
        pc = pos
        while pc < pos+length:
            ins = calls.insns.get(pc)
            if not ins or ins.size <= 0 or calls.image[pc] != ins.op:
                raise UnsupportedLeaf("sprite instruction")
            if start == address or (address == INIT and start == PUBLISH):
                code.append((pc+0xc00000,ins.mnem,ins.mode,ins.operand or 0))
                if ins.mnem in ("JSR","JSL"):
                    if ins.target is None:
                        raise UnsupportedLeaf("indirect sprite child")
                    sites.append((pc+0xc00000,ins.target+0xc00000))
            pc += ins.size
        if pc != pos+length:
            raise UnsupportedLeaf("sprite boundary")
    if set(edges) != {target for _,target in sites} or (
            DRAIN in spans and calls.image[0x8c53] != 0x60):
        raise UnsupportedLeaf("sprite dependency")
    return SpritePlan(KINDS[address],SLOTS,False,False,1024,()),tuple(code),tuple(sites)


def emit(address,signature):
    """Build private little-endian fields, never a simulated address space."""
    index = SLOTS.index
    code = signature+f"""
{{
    uint16_t w[{len(SLOTS)}], a=first, x=second, y=third, flags=out[2];
    for (unsigned i=0;i<{len(SLOTS)};++i) w[i]=out[i+3];
    uint8_t *p=(uint8_t*)w;
    uint16_t mode=w[23], base=mode==1 ? 0x500u : 0x800u;
    uint8_t *buf=(uint8_t*)(w+(mode==1 ? {index(0x500)} : {index(0x800)}));
    uint16_t *counts=w+{index(COUNTS[0])};
    (void)counts;
"""
    if address != CLEAR:
        code += "    if (mode!=1 && mode!=2) return 65535u;\n"
    if address in (CLEAR,INIT):
        code += """
    for (unsigned i=0;i<4;++i) counts[i]=0;
    p[3]=p[5]=p[7]=0; p[4]=base>>8; p[6]=p[8]=(base+512)>>8;
    p[10]=128;
    for (unsigned i=1;i<512;i+=4) buf[i]=224;
    a=(a&65280u)|224u; x=base+512; flags&=65u;
"""
        if address == INIT:
            code += "    p[9]=0;\n"
    if address in (DRAIN,PUBLISH,EMIT):
        code += f"""
    const uint8_t *list=(uint8_t*)(w+{index(0x3000)});
    if ((p[5]|(p[6]<<8))!=base+512 || (p[9] && p[9]!=126)
        || p[8]!=p[6] || p[7]>32) return 65535u;
"""
        if address != EMIT:
            code += f"""
    for (unsigned k=0;k<4;++k) {{
        a=w[{index(0x2402)}]; x=0;
        if (!counts[k]) continue;
        if (counts[k]!=2) return 65535u;
        const uint16_t *row=counts+4+4*k;
        a=row[0]; x=row[1]; y=row[2]; p[11]=row[3]; p[12]=row[3]>>8;
"""
        code += """
    {
        uint16_t left=x, top=y;
        p[155]=x; p[156]=x>>8; p[157]=y; p[158]=y>>8;
        y=a; x=p[3]|(p[4]<<8);
        if (x<base || x>base+512 || (x&3u)) return 65535u;
        for (unsigned fuel=8; x<base+512; ) {
            if (!fuel-- || p[11]!=126 || y<0x3000 || y>0x303b) return 65535u;
            const uint8_t *s=list+(y-0x3000);
            if (s[0]==128) { y=s[1]|(s[2]<<8); continue; }
            uint16_t yy=top+(int8_t)s[0]-1;
            a=(yy&65280u)|s[4];
            if (yy<224 || yy>=65504) {
                p[159]=yy; p[160]=yy>>8;
                uint8_t *obj=buf+(x-base);
                obj[2]=s[1]; obj[3]=s[2];
                uint16_t xx=left+(int8_t)s[3];
                obj[0]=xx; a=(xx<<8)|s[4];
                if (xx<256 || xx>=65280) {
                    uint8_t full=p[10]&2;
                    p[10]=(p[10]>>2)|((xx>>9)&64u)|((s[4]&1u)<<7);
                    if (full) {
                        if (p[7]>=32) return 65535u;
                        buf[512+p[7]++]=p[10]; p[10]=128;
                    }
                    obj[1]=yy; x+=4;
                }
            }
            if ((s[4]&128u) || x==base+512) break;
            y+=5;
        }
        p[3]=x; p[4]=x>>8;
    }
"""
        if address != EMIT:
            code += "        x=2;\n    }\n"
    if address in (INIT,PUBLISH):
        code += """
    uint8_t bits=p[10];
    if (!bits || p[7]>32 || p[8]!=(base+512)>>8) return 65535u;
    if (bits!=128) {
        do { uint8_t done=bits&2; bits>>=2; if (done) break;
             if (!bits) return 65535u;
        } while (1);
    }
    buf[512+p[7]]=bits;
    x=(mode-1)*2;
    for (unsigned i=0;i<8;++i) {
        p[65+4*i+x]=p[49+2*i]; p[66+4*i+x]=p[50+2*i];
    }
    p[44]=mode; p[46]=mode^3;
    a=(p[64]<<8)|p[46]; flags&=64u;
"""
    return code+f"""
    for (unsigned i=0;i<{len(SLOTS)};++i) out[3+i]=w[i];
    out[0]=x; out[1]=y; out[2]=flags;
    return a;
}}
"""
