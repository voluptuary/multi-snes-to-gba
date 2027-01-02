from dataclasses import dataclass, replace
from hashlib import sha256

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port.native_leaf import UnsupportedLeaf
from tools.port import poll_contracts
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


HEADER, SURFACE, COLLISION, MOSAIC = 0xc01ded, 0xc054c9, 0xc05ff6, 0xc087ab
FADE, BRIGHTNESS, DELAY = 0xc087ce, 0xc0879d, 0xc0878b
RELEASE, SAVE_ALIAS = 0xc01b15, 0xc08391
REASSIGN, BLIT = 0xc01c11, 0xc01d38
TABLES = {
    "11b609d5c22c8045e54c7f3b78d87a81bd306c75c39a53f1aaf4a971c7bd6b50": (0xdf840a, 477),
    "c085b3f7b1fb1c1118c8f61128910e35f7013e7334e8c162db4e502d36e9bee5": (0xde3fcd, 464),
}
BODIES = {
    REASSIGN: (65, ("1201ee1a4be20fb8d6345f9008dd5f5cb2a0b5d13283c5f50eef10b50f6a867c",)),
    BLIT: (181, ("ccaab5bf51419c284f5ba65716111c0b50195758961b8c9327b1c500e2ac2521",)),
    RELEASE: (129, ("5b01ce373ae2c509fb8eb2b8022789bf7b6e87881154e447bcba82415d5a96c9",)),
    SAVE_ALIAS: (39, ("7b67f59ec15f355c4882fab429732a0c692240cb8c9b80b3a95332d70e1fc390",)),
    FADE: (70, ("29b1c5eb9d1aaf7caf95ed2b7e93ea424dddbfdf9d51ce1d7c3adabcc128475e",)),
    HEADER: (92, TABLES),
    SURFACE: (58, ("a72de3c9f15c29206c419ae16740c3afa3c13bea22082c93babe30cd91aee6a7",)),
    COLLISION: (326, ("ea10a351dec7fc36c530190e8bbbc61d8aed0a92485c2dc360c6beb2729c169c",)),
    MOSAIC: (35, ("edc850639965530ce08eabf0976098f796cc0e8aa384ce83cb53de1233b0ff91",)),
}
ACTORS = (0x332a, 0x2af6, 0x3366, 0x33a2, 0x33de, 0x1a4a, 0xa62,
          0x289e, 0x2c9a, 0xbca, 0xb8e)
COUNT = 23


@dataclass(frozen=True)
class FieldPlan(Plan):
    @property
    def columns(self):
        return ((0xc4303c, 2, 0, 2, 88),) if self.kind == "record_blit" else ()

    @property
    def uses_sram(self):
        return self.kind == "save_alias"

    def constants(self, image):
        if self.kind != "sprite_header":
            return super().constants(image)
        data = []
        start = self.table - 0xc00000
        end = start + 4 * self.cases // 16
        if start < 0 or end > len(image) or start >> 16 != (end-1) >> 16:
            raise UnsupportedLeaf("sprite table extent")
        for i in range(start, end, 4):
            ptr = int.from_bytes(image[i:i+4], "little")
            offset = ptr - 0xc00000
            if offset < 0 or offset + 3 > len(image):
                raise UnsupportedLeaf("sprite header pointer")
            data.extend((ptr & 65535, ptr >> 16,
                         int.from_bytes(image[offset:offset+2], "little"), image[offset+2]))
        return tuple(data)

    def sample(self, n, a, x, inputs):
        row = n // 16
        if self.kind == "reassign":
            if row < 8:
                a = (0x8000, 0x80, 0, 0xff, 0x7fff, 1, 126, 127)[row]
            words = list(inputs)
            for j in range(row%3, 88, 3):
                pos = self.slots.index(0x4a00)+j//2
                shift = 8*(j%2)
                words[pos] = words[pos]&~(255<<shift) | (((a&255)|128)<<shift)
            return a, x, tuple(words)
        if self.kind == "record_blit":
            count = row%9
            words = list(inputs)
            words[13] = 0x3000
            words[14] = (words[14]&0xff00)|126
            words[15] = (words[15]&0xff00)|count
            last = 896-10*count
            a = (0, 1, last, last-1, a%(last+1))[n%5]
            return a, row//9, tuple(words)
        if self.kind == "release_runs":
            if row < 4:
                return (0, 0x467d, 0x49ff, 65535)[row], x, inputs
            count = (2, 4, 8, 64, 179)[row % 5]
            start = (row*31) % (897-5*count)
            words = list(inputs)
            for i in range(count):
                pos = start+5*i+4
                index = self.slots.index(0x467e)+pos//2
                flag = 128 << (8*(pos % 2))
                words[index] &= ~flag
                if i in (count//2-1, count-1):
                    words[index] |= flag
            return 0x467e+start, x, tuple(words)
        if self.kind == "sprite_header":
            return row, x, inputs
        if self.kind == "surface":
            return (a & ~63) | (n & 63), (x & ~63) | (n >> 6), inputs
        if self.kind in ("mosaic", "save_alias"):
            return a, x, inputs
        w = list(inputs)

        def put(pos, value):
            w[self.slots.index(pos)] = value

        subject = row % COUNT
        mode = row // COUNT
        put(0x5d56, 2 if mode == 1 else 0)
        put(0x9883, 12 if mode == 2 else 0)
        put(0x81, int(mode == 3))
        put(0x5d58, mode & 1)
        for i in range(COUNT):
            put(0x332a+2*i, int(mode != 0 and i == subject))
        put(0x2af6+2*subject, (2, 6, 0)[subject % 3])
        if 4 <= mode < 14:
            for base in ACTORS[2:6]:
                put(base+2*subject, 4)
            put(0xa62+2*subject, 65535 if mode == 4 else 0)
            put(0x289e+2*subject, 0x8000 if mode == 5 else 0)
            put(0x2c9a+2*subject, 0)
            a, x = 200, 100
            put(0xbca+2*subject, x + (0, -4, 4, 0)[mode % 4])
            put(0xb8e+2*subject, a + (0, 0, 0, -8)[mode % 4])
        elif mode >= 14:
            for i in range(COUNT):
                put(0x332a+2*i, 1)
        return a, x, tuple(w)

    def invalid(self):
        if self.kind == "record_blit":
            _, _, good = self.sample(8*16, 0, 0, [0]*len(self.slots))
            yield 817, 0, good
            yield 0, 81, good
            for pos, value in ((13, 0x3001), (14, 127), (15, 9)):
                words = list(good)
                words[pos] = value
                yield 0, 0, tuple(words)
        if self.kind == "sprite_header":
            yield self.cases // 16, 0, (0xaaaa,)*len(self.slots)
        if self.kind == "release_runs":
            yield 0x467e, 0, (0,)*len(self.slots)
            yield 0x49fe, 0, (65535,)*len(self.slots)


def layout(address, digest):
    if address == REASSIGN:
        return FieldPlan("reassign", (*range(PROBE_D-16, PROBE_D, 2),
                         *range(0x49fe, 0x4a5a, 2)), False, False, 2048, ())
    if address == BLIT:
        slots = (*range(PROBE_D-26, PROBE_D, 2), PROBE_D+14, PROBE_D+16,
                 *range(0x3000, 0x3054, 2), *range(0x467c, 0x4a00, 2))
        return FieldPlan("record_blit", slots, False, False, 81*9*16, ())
    if address == RELEASE:
        return FieldPlan("release_runs", (*range(PROBE_D-18, PROBE_D, 2),
                         *range(0x467c, 0x4a00, 2)), False, False, 1024, ())
    if address == SAVE_ALIAS:
        return FieldPlan("save_alias", (0xa36,), False, False, 256, ())
    if address == HEADER:
        table, count = TABLES[digest]
        return FieldPlan("sprite_header", (*range(PROBE_D-16, PROBE_D, 2), 0x467a, 0x467c),
                         False, False, count*16, ((0, count-1),), table)
    if address == SURFACE:
        return FieldPlan("surface", (*range(PROBE_D-18, PROBE_D, 2), 0x5da8, 0x5daa,
                                    *range(0xe000, 0xf002, 2)), False, False, 4096, ())
    if address == MOSAIC:
        return FieldPlan("mosaic", (PROBE_D-2, 13, 16), False, False, 1024, ())
    slots = (*range(PROBE_D-30, PROBE_D, 2), 0x5d56, 0x9883, 0x81, 0x5d58, 0x28cc,
             *(base+2*i for base in ACTORS for i in range(COUNT)))
    return FieldPlan("collision", slots, False, False, COUNT*18*16, ())


@dataclass(frozen=True)
class FadePlan(poll_contracts.PollPlan):
    def sample(self, n, a, x, inputs):
        count, _, words = poll_contracts.PollPlan.sample(replace(self, kind="delay"), n, a, x, inputs)
        step = (8, 9, 10, 11, 12, 13, 14, 15, 128, 255)[n//32 % 10]
        return (a & 0xff00) | step, count, words

    def invalid(self):
        _, _, valid = self.sample(0, 0, 0, [0]*len(self.slots))
        for a, x in ((0, 1), (7, 1), (8, 0), (8, 3)):
            yield a, x, valid
        for _, _, words in super().invalid():
            yield 8, 1, words


def recognize(calls, address, size, edges):
    offset = address-0xc00000
    length, accepted = BODIES[address]
    digest = sha256(calls.image[offset:offset+size]).hexdigest()
    kind = "JSL" if address in (COLLISION, FADE, RELEASE, SAVE_ALIAS, REASSIGN) else "JSR"
    required = {BRIGHTNESS, MOSAIC, DELAY} if address == FADE else set()
    if (size != length or digest not in accepted or set(edges) != required
            or calls.contracts[address] != {(kind, False, False)}):
        raise UnsupportedLeaf("field entry, body or dependencies")
    code, sites = [], []
    pc = offset
    while pc < offset + size:
        i = calls.insns.get(pc)
        if (not i or calls.image[pc] != i.op or OPCODES[i.op] != (i.mnem, i.mode)
                or operand_size(i.mode, i.m, i.x)+1 != i.size
                or int.from_bytes(calls.image[pc+1:pc+i.size], "little") != (i.operand or 0)):
            raise UnsupportedLeaf("field decode")
        code.append((pc+0xc00000, i.mnem, i.mode, i.operand or 0))
        if i.mnem in ("JSR", "JSL"):
            target = i.operand if i.mnem == "JSL" else 0xc00000+i.operand
            if i.target != target-0xc00000 or i.m or i.x:
                raise UnsupportedLeaf("field call or width")
            sites.append((0xc00000+pc, target))
        pc += i.size
    if pc != offset+size or code[-1][1] != ("RTL" if kind == "JSL" else "RTS"):
        raise UnsupportedLeaf("field exit")
    if {target for _, target in sites} != required:
        raise UnsupportedLeaf("field call inventory")
    if address == FADE:
        recognize(calls, MOSAIC, BODIES[MOSAIC][0], ())
        if (sha256(calls.image[0x879d:0x87a7]).hexdigest() !=
                "0ef4b2f89d57f42e45ef037c3d2743301ec8e4054e38a62baaf0c699e1a48039"
                or calls.contracts[BRIGHTNESS] != {("JSR", False, False)}):
            raise UnsupportedLeaf("brightness helper")
        delay, short, _ = poll_contracts.compile_poll(calls, calls.scan(DELAY))
        if short or delay.kind != "delay":
            raise UnsupportedLeaf("fade delay")
        slots = (*delay.slots, 13, 16, 40, *range(PROBE_D-8, PROBE_D, 2))
        plan = FadePlan("fade", slots, False, False, 640, (), pad=delay.pad, pad_entry=delay.pad_entry)
        return plan, tuple(code), tuple(sites)
    plan = layout(address, digest)
    plan.constants(calls.image)
    return plan, tuple(code), ()


def emit(plan, signature, calls):
    if plan.kind == "reassign":
        # $8000 is a full-word wildcard. Only the byte store narrows X;
        # the last comparison determines whether A exits as X or A.
        return signature+"""
{
    (void)third;
    uint16_t *w=out+3, a=first;
    w[1]=(first&255u)|128u; w[7]=first;
    uint8_t *ids=(uint8_t*)(w+9);
    for (uint16_t i=0; i<88; ++i) {
        a=first;
        if (ids[i]==w[1] || first==32768u) ids[i]=a=second;
    }
    out[0]=88; out[1]=second; out[2]=1;
    return a;
}
"""
    if plan.kind == "record_blit":
        # Both rows use the same tile sequence, but the source pointer
        # advances by five bytes per record without rewinding between rows.
        return signature+f"""
{{
    uint16_t *d=out+3, count=d[15]&255u;
    const uint8_t *src=(const uint8_t*)(d+{plan.slots.index(0x3002)});
    uint8_t *dst=(uint8_t*)(d+{plan.slots.index(0x467e)});
    const uint16_t *tiles=d+{len(plan.slots)};
    if (second>80u || count>8u || first+10u*count>896u ||
        d[13]!=0x3000 || (d[14]&255u)!=126u) return 65535u;
    uint16_t x=first;
    d[1]=d[11]=count; d[2]=second; d[3]=0x3002; d[4]=d[14]; d[10]=2; d[12]=third;
    for (unsigned row=0;row<2;++row) {{
        for (d[9]=0;d[9]<count;++d[9]) {{
            uint16_t tile=tiles[second+d[9]];
            d[0]=(third<<8)|(tile>>8); d[7]=tile; d[8]=x+1;
            dst[x]=src[0]; dst[x+1]=tile; dst[x+2]=(src[2]&254u)|(third&255u)|(tile>>8);
            dst[x+3]=src[3]; dst[x+4]=src[4]; x+=5; src+=5; d[3]+=5;
        }}
    }}
    out[0]=x; out[1]=2; out[2]=1;
    uint16_t a=count;
    return a;
}}
"""
    if plan.kind == "save_alias":
        # The two stores address the same byte on both 8 KiB patched images.
        return signature+"""
{
    (void)first;
    uint16_t a=out[3];
    ((uint8_t*)(out+4))[8176]=49;
    out[0]=second; out[1]=third; out[2]=(out[2]&64u)|1u|((a>>8)&128u)|(!a<<1);
    return a;
}
"""
    if plan.kind == "release_runs":
        # Validate both terminators before changing any packed record.
        return signature+"""
{
    uint16_t a=first, x=second, y=third;
    uint16_t *w=out+3;
    if (a>=0x467eu && a<=0x49feu) {
        uint8_t *p=(uint8_t*)(w+10);
        uint16_t start=a-0x467eu, pos=start;
        for (unsigned count=0; count<2;) {
            if (pos>891) return 65535u;
            y=p[pos+4];
            count+=y>>7;
            pos+=5;
        }
        for (uint16_t i=start;i<pos;++i) p[i]=255;
        x=w[7]=0x467eu+pos-1;
        w[8]=pos;
        a=w[1]=2;
    }
    out[0]=x; out[1]=y; out[2]=first>=0x467eu;
    return a;
}
"""
    if plan.kind == "fade":
        delay, _, body = poll_contracts.compile_poll(calls, calls.scan(DELAY))
        return body+signature+f"""
{{
    uint16_t step=first&255u, p=out[2];
    if (step<8 || !second || second>2) return 65535u;
    uint16_t *w=out+{3+len(delay.slots)};
    if (step<15) {{
        rule_c0878b(second,second,third,out);
        if (out[0]!=0) return 65535u;
        out[2]=p;
    }} else {{
        out[0]=second;
        out[1]=third;
    }}
    w[0]=(w[0]&65280u)|15u;
    w[1]&=65280u;
    w[2]=0;
    if (step<15 && third) w[3]=third;
    w[4]=first; w[5]=second; w[6]=third;
    uint16_t a=15;
    return a;
}}
"""
    if plan.kind == "mosaic":
        return signature+"""
{
    uint16_t *w=out+3;
    uint16_t a=first | ((~w[1] & 15u)<<4);
    w[0]=first;
    w[2]=(w[2]&65280u)|(a&255u);
    out[0]=second; out[1]=third;
    return a;
}
"""
    if plan.kind == "sprite_header":
        return signature+f"""
{{
    (void)third;
    if (first>={plan.cases//16}u) return 65535u;
    uint16_t *w=out+3;
    const uint16_t *record=w+10+first*4;
    w[3]=w[5]=record[0]; w[4]=w[6]=record[1]; w[7]=first;
    w[8]=record[2]>>12; w[9]=record[2]&255u;
    out[0]=second; out[1]=2; out[2]=(record[2]>>11)&1u;
    uint16_t a=record[3];
    return a;
}}
"""
    if plan.kind == "surface":
        return signature+"""
{
    (void)third;
    uint16_t *w=out+3;
    w[1]=first&63u; w[7]=first; w[8]=second;
    uint16_t index=((second&63u)<<6)+w[1];
    uint16_t a=(w[11+(index>>1)]>>((index&1u)*8))&255u;
    if (a&16u) { w[9]=first; w[10]=second; }
    out[0]=(a&16u) ? second : index; out[1]=a; out[2]=0;
    return a;
}
"""
    return collision(signature)


def collision(signature):
    return signature+f"""
{{
    if (third>={COUNT}u) return 65535u;
    uint16_t *d=out+3;
    const uint16_t (*actor)[{COUNT}]=(const uint16_t (*)[{COUNT}])(d+20);
    uint16_t x=third*2, y=third, flags=0;
    d[14]=second; d[1]=first; d[13]=65535;
    if (actor[0][third] && !(d[15]&2u)) {{
        flags=d[16]>=12;
        if (d[16]!=12 && !d[17]) {{
            uint16_t type=actor[1][third], alt=(type==2 || type==6);
            d[12]=actor[2+alt*2][third]; d[2]=actor[3+alt*2][third];
            y=d[1]=d[12]; d[11]=first-y; d[10]=y*2;
            d[14]=second-d[2];
            flags=((second^d[2])&(second^d[14])&32768u) ? 64 : 0;
            for (d[1]=d[9]=0; d[9]<{COUNT}; d[1]=++d[9]) {{
                uint16_t i=d[9];
                x=i*2;
                if (actor[6][i]==65535 || actor[7][i]==32768 ||
                    (d[18] && (uint16_t)(actor[8][i]+1)>=32769) || !actor[0][i])
                    continue;
                type=actor[1][i]; alt=(type==2 || type==6);
                y=actor[2+alt*2][i]; d[1]=d[8]=actor[3+alt*2][i];
                d[7]=actor[9][i]-d[1];
                uint16_t top=d[7]-d[2];
                flags=((d[7]^d[2])&(d[7]^top)&32768u) ? 64 : 0;
                if (top>=d[14]) continue;
                uint16_t bottom=d[8]+d[7];
                flags=((d[8]^bottom)&(d[7]^bottom)&32768u) ? 64 : 0;
                if (bottom<=d[14]) continue;
                d[1]=y; d[7]=actor[10][i]-y;
                x=y*2;
                uint16_t left=d[7]-d[10];
                flags=((d[7]^d[10])&(d[7]^left)&32768u) ? 64 : 0;
                if (left>=d[11]) continue;
                d[1]=x;
                uint16_t right=d[7]+x;
                flags=((d[7]^right)&(x^right)&32768u) ? 64 : 0;
                if (right<=d[11]) continue;
                d[1]=d[13]=i;
                break;
            }}
            flags|=1;
        }}
    }}
    uint16_t a=d[19]=d[13];
    out[0]=x; out[1]=y; out[2]=flags;
    return a;
}}
"""
