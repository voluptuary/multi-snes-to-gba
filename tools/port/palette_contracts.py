"""Bounded BGR555 scaling, palette copy and signed transition steps."""
from dataclasses import dataclass
from hashlib import sha256

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


SCALE, COPY, STEPS = 0xc49496, 0xc4954c, 0xc4958e
# The shift loops include the instruction immediately before the entry.
# The signed divide falls through into the unsigned divider.
SPANS = {
    SCALE: ((SCALE,182),(0xc09032,84),(0xc0923d,6),(0xc09250,6)),
    COPY: ((COPY,66),),
    STEPS: ((STEPS,345),(0xc08f15,13),(0xc491ee,26),(0xc090e6,25),(0xc0914b,49)),
}
DIGESTS = {
    SCALE: "2a02141f5de7ca9010eeac84425c62899615c9300eba9565c0e1bb9088441429",
    COPY: "b1f4cb5054a5951816f9cae377ca3a81a8820d2a27ecb55630699ec58ffe01d5",
    STEPS: "e553afb772a23bd7b34f451b090131abb5d20041f2bd550d6b1b1de51662a00e",
}
MUL = (0xb0,0xb2,0xb4,0xb6,0xc4)
SOURCE = tuple(range(0x2ffe,0x3202,2))
STRENGTHS = (*range(52),255,256,32768,65535)


@dataclass(frozen=True)
class PalettePlan(Plan):
    def sample(self, n, a, x, inputs):
        row = n//16
        if self.kind == "scale_color":
            return a,STRENGTHS[row%len(STRENGTHS)],inputs
        if self.kind == "scale_palette":
            words = list(inputs)
            j = self.slots.index(PROBE_D+14)
            words[j:j+2] = [0x3000,0x7e]
            return STRENGTHS[row],x,tuple(words)
        masks = (0,65535,0x5555,0xaaaa,1,0x8000)
        return 1+row%8,masks[row//8],inputs

    def invalid(self):
        if self.kind == "scale_palette":
            _,_,good = self.sample(0,0,0,[0]*len(self.slots))
            for address in (PROBE_D+14,PROBE_D+16):
                w = list(good)
                w[self.slots.index(address)] += 1
                yield 0,0,tuple(w)


def recognize(calls, address, size, edges):
    ret = "RTL" if address == COPY else "RTS"
    if (size != SPANS[address][0][1]
            or calls.contracts[address] != {("JSL" if ret=="RTL" else "JSR",False,False)}):
        raise UnsupportedLeaf("palette entry")
    spans = SPANS[address]
    if sha256(b"".join(calls.image[p-0xc00000:p-0xc00000+n] for p,n in spans)).hexdigest() != DIGESTS[address]:
        raise UnsupportedLeaf("palette instruction or dependency changed")
    pc = address
    code, sites = [], []
    while pc < address+size:
        offset = pc-0xc00000
        i = calls.insns.get(offset)
        if (not i or calls.image[offset]!=i.op or OPCODES[i.op]!=(i.mnem,i.mode)
                or operand_size(i.mode,i.m,i.x)+1!=i.size
                or int.from_bytes(calls.image[offset+1:offset+i.size],"little")!=(i.operand or 0)):
            raise UnsupportedLeaf("palette decode")
        code.append((pc,i.mnem,i.mode,i.operand or 0))
        if i.mnem in ("JSR","JSL"):
            target = i.operand if i.mnem == "JSL" else (pc&0xff0000)|i.operand
            # The shifters run with byte indices. Only the fill enters
            # with a short accumulator, and returns with a full word.
            if (i.target != target-0xc00000 or i.m != (target == 0xc08f15)
                    or i.x != (target in (0xc0923e,0xc09251))):
                raise UnsupportedLeaf("palette target or width")
            sites.append((pc,target))
        pc += i.size
    if pc!=address+size or set(edges)!={p for _,p in sites} or code[-1][1]!=ret:
        raise UnsupportedLeaf("palette extent or call inventory")
    if address == COPY:
        recognize(calls,SCALE,182,[0xc09032,0xc0923e,0xc09251])
    return layout(address),tuple(code),tuple(sites)


def layout(address):
    if address == SCALE:
        slots = (*MUL,*range(PROBE_D-20,PROBE_D,2))
        plan = PalettePlan("scale_color",slots,False,False,16*len(STRENGTHS)*4,())
    elif address == COPY:
        slots = (*MUL,*range(PROBE_D-36,PROBE_D,2),PROBE_D+14,PROBE_D+16,
                 *SOURCE,*range(0xfffe,0x10202,2))
        plan = PalettePlan("scale_palette",slots,False,False,16*len(STRENGTHS),())
    else:
        slots = (*MUL[:3],*range(PROBE_D-48,PROBE_D,2),*SOURCE,*range(0xfffe,0x11202,2))
        plan = PalettePlan("palette_steps",slots,False,False,8*6*16,((1,8),))
    return plan


def emit(plan, signature):
    slot = plan.slots.index
    if plan.kind == "palette_steps":
        return signature+f"""
{{
    if (first<1 || first>8 || third!=0x3000) return 65535u;
    uint16_t *w=out+3, *d=w+{slot(PROBE_D-34)}, *base=w+{slot(0x10000)};
    const uint16_t *src=w+{slot(0x3000)};
    for (uint32_t i=0;i<256;++i) {{
        uint16_t color=src[i];
        if (!(second & (1u<<(i>>4)))) base[i]=color;
        for (uint32_t ch=0;ch<3;++ch) {{
            int32_t from=(base[i]>>(5*ch))&31, to=(color>>(5*ch))&31;
            int32_t delta=(from-to)*256;
            base[(1+ch)*256+i]=delta/first;
            base[(4+ch)*256+i]=to<<8;
        }}
        base[7*256+i]=base[8*256+i]=0;
    }}
    // The last blue-component divide leaves its direct-page scratch,
    // rotated sign word and the carry from the component subtraction.
    int32_t blue=(src[255]>>10)&31, delta=(((base[255]>>10)&31)-blue)*256;
    uint16_t mag=delta<0 ? -delta : delta, q=mag/first;
    w[0]=(q>>1)|((delta>=0)<<15); w[1]=first; w[2]=(((uint16_t)delta^first)<<1)|(delta>=0);
    d[-6]=blue;
    d[1]=256; d[2]=510; d[3]=0; d[4]=127; d[5]=510; d[6]=127;
    d[7]=512; d[8]=127; d[9]=first; d[10]=third+510;
    d[11]=d[12]=d[13]=256; d[14]=first; d[15]=0; d[16]=third;
    out[0]=510; out[1]=mag%first; out[2]=1;
    uint16_t a=256;
    return a;
}}
"""
    # CPX #50 equal bypasses the two X8 shift loops. On all other paths
    # the last REP widens the truncated green product and Y=$FF.
    helper = """
static uint16_t scale_bgr555(uint16_t color, uint16_t level, uint16_t *w, uint16_t *out)
{
    uint16_t *d=w+5, r=7936, g=7936, b=7936;
    d[9]=color;
    if (level==50) { out[0]=level; out[2]=1; return color; }
    if (level<50) {
        uint16_t scale=5*level;
        r=(color&31)*scale; g=((color>>5)&31)*scale; b=((color>>10)&31)*scale;
        d[7]=g; d[8]=scale;
        w[0]=b; w[1]=0; w[2]=scale; w[3]=(color>>10)&31; w[4]+=3;
    }
    d[1]=r>>8; d[2]=(g>>8)<<5; d[9]=b;
    out[0]=g&255; out[1]=255; out[2]=0;
    return d[1]|d[2]|((b>>8)<<10);
}
"""
    if plan.kind == "scale_color":
        return helper+signature+"""
{
    out[1]=third;
    uint16_t a=scale_bgr555(first,second,out+3,out);
    return a;
}
"""
    return helper+signature+f"""
{{
    (void)second; (void)third;
    uint16_t *w=out+3, *d=w+{slot(PROBE_D-16)};
    if (w[{slot(PROBE_D+14)}]!=0x3000 || (w[{slot(PROBE_D+16)}]&255)!=126)
        return 65535u;
    const uint16_t *src=w+{slot(0x3000)};
    uint16_t *dest=w+{slot(0x10000)}, a=0;
    for (uint32_t i=0;i<256;++i) {{
        a=scale_bgr555(src[i],first,w,out);
        dest[i]=a;
    }}
    d[1]=first; d[3]=512; d[4]=127; d[5]=0x3200;
    d[6]=w[{slot(PROBE_D+16)}]; d[7]=256;
    out[1]=256; out[2]=1;
    return a;
}}
"""
