from dataclasses import dataclass
from hashlib import sha256

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port import actor_alloc, cell_contracts, field_contracts
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import PROBE_D


SPAWN, RECORDS, EXTRA = 0xc01e49, 0xc01a9d, 0xf8ad2a
VARIANTS = {
    "797cbb7c132930eaaa6894f3e0db858a330780e3e8f0348093916f26240c7722": True,
    "ac989ee87bb5e666c6e5355a59abc200a2db58e8c263668a5ff6afe01edfb628": False,
}
RECORD_DIGEST = "a11782dd1ed13a54b55f52c8154ca81d9db65a6d9736350c416ce47c5d9d7d76"
EXTRA_DIGEST = "f1b903b34d28fed8fcaa2cd4c581656dc9b151b12c8b0986325aabf83dedd801"
SHAPES = 17


def read(image, address, length):
    pos = address-0xc00000
    if pos < 0 or pos+length > len(image) or (address & 65535)+length > 65536:
        raise UnsupportedLeaf("spawn ROM extent")
    return image[pos:pos+length]


def pointer(image, address):
    return int.from_bytes(read(image, address, 4), "little")


def shapes(image, table, records):
    first = {}
    for i in range(records):
        ptr = pointer(image, table+4*i)
        header = read(image, ptr, 10)
        first.setdefault(header[2], i)
        if all(k in first for k in range(SHAPES)):
            return tuple(first[k] for k in range(SHAPES))
    raise UnsupportedLeaf("missing sprite shapes")


@dataclass(frozen=True)
class SpawnPlan(cell_contracts.CellPlan):
    ids: tuple = ()
    dims: tuple = ()
    script_table: int = 0

    @property
    def columns(self):
        return (*super().columns, (self.script_table, 770, 0, 770, 1), (0xc4303c, 2, 0, 2, 88))

    def records(self, image):
        data = []
        for shape, index in enumerate(self.ids):
            h = pointer(image, self.table+4*index)
            pat = pointer(image, 0xc42b0d+shape*4)
            header = read(image, h, 10)
            count, split = read(image, pat, 2)
            width, height = self.dims[shape]
            if (header[2] != shape or (header[1]>>4, header[0]) != (width, height)
                    or not 1 <= width <= 8 or not 1 <= height <= 16
                    or count != ((width+1)//2)*((height+1)//2) or split > count):
                raise UnsupportedLeaf("spawn header or pattern")
            pattern = read(image, pat, 2+10*count)
            data.extend((index, h&65535, h>>16, pat&65535, pat>>16, shape))
            data.extend(int.from_bytes(header[j:j+2],"little") for j in range(0,10,2))
            data.append(int.from_bytes(read(image, 0xc42aeb+shape*2, 2), "little"))
            data.extend(int.from_bytes(pattern[j:j+2],"little") for j in range(0,len(pattern),2))
        return tuple(data)

    def constants(self, image):
        return self.records(image)+super().constants(image)

    def sample(self, n, a, x, inputs):
        row = n//16
        words = list(inputs)

        def put(pos, value):
            words[self.slots.index(pos)] = value

        if row == SHAPES*4:
            put(0x436c, 1)
            return 65535, x, tuple(words)
        put(0x436c, 0)
        head = 8*(n%32)
        put(0, head | (((head+128)&255)<<8))
        put(13, 0)
        put(153, 0)
        for base, length, start, used, free in ((0x4a00, 44, n%4, 0x0101, 0),
                                                (0x467e, 448, n%5, 0, 65535)):
            j = self.slots.index(base)
            words[j:j+length] = [used]*start+[free]*(length-start)
        actor = self.actor(n)
        put(0xa50, 65535)
        put(0xa52, actor*2)
        put(0xa9e+actor*2, 65535)
        put(0xa54, (n%70)*2)
        put(0x125a+(n%70)*2, 65535)
        return self.ids[row%SHAPES], (n*37+row)%256, tuple(words)

    def actor(self, n):
        return (n//16+n%16)%16

    def selector(self, n):
        return 65535 if (n//16//SHAPES)&1 else self.actor(n)

    def invalid(self):
        a, x, good = self.sample(5, 0, 0, [0]*len(self.slots))
        yield 65535, 0, good
        yield a, 256, good
        yield next(i for i in range(65535) if i not in self.ids), x, good
        for pos, value in ((0xa52, 65535), (0xa54, 140), (0xa50, 1)):
            words = list(good)
            words[self.slots.index(pos)] = value
            yield a, x, tuple(words)
        for base, length, occupied in ((0x4a00, 44, 0x0101), (0x467e, 448, 0)):
            words = list(good)
            start = self.slots.index(base)
            words[start:start+length] = [occupied]*length
            yield a, x, tuple(words)
        words = list(good)
        words[self.slots.index(0)] = 16 << 8
        yield self.ids[2], x, tuple(words)

    def visits(self, a, x, inputs):
        if a == 65535:
            return 0
        width, height = self.dims[self.ids.index(a)]
        return super().visits(width, height, inputs)


def recognize(calls, size, edges):
    image = calls.image
    ebbr = VARIANTS.get(sha256(read(image, SPAWN, 680)).hexdigest())
    if ebbr is None or size != 680 or calls.contracts[SPAWN] != {("JSL", False, False)}:
        raise UnsupportedLeaf("sprite spawn ABI")
    if (calls.contracts[RECORDS] != {("JSL", False, False)}
            or sha256(read(image, RECORDS, 120)).hexdigest() != RECORD_DIGEST):
        raise UnsupportedLeaf("record allocator body")
    if ebbr and (sha256(read(image, EXTRA, 13)).hexdigest() != EXTRA_DIGEST
                 or calls.contracts[EXTRA] != {("JSL", False, False)}):
        raise UnsupportedLeaf("actor extension")
    for addr in (field_contracts.REASSIGN, field_contracts.BLIT):
        field_contracts.recognize(calls, addr, field_contracts.BODIES[addr][0], ())
    addr = field_contracts.HEADER
    layout, _, _ = field_contracts.recognize(calls, addr, field_contracts.BODIES[addr][0], ())
    code, sites = [], []
    pc = SPAWN
    while pc < SPAWN+size:
        i = calls.insns.get(pc-0xc00000)
        if (not i or i.x or read(image, pc, 1)[0] != i.op or OPCODES[i.op] != (i.mnem, i.mode)
                or operand_size(i.mode,i.m,i.x)+1 != i.size
                or int.from_bytes(read(image, pc+1, i.size-1), "little") != (i.operand or 0)):
            raise UnsupportedLeaf("spawn decode")
        code.append((pc, i.mnem, i.mode, i.operand or 0))
        if i.mnem in ("JSR", "JSL"):
            target = 0xc00000+i.operand if i.mnem == "JSR" else i.operand
            if i.target != target-0xc00000 or i.m:
                raise UnsupportedLeaf("spawn callee width")
            sites.append((pc, target))
        pc += i.size
    if pc != SPAWN+size or code[-1][1] != "RTL" or set(edges) != {t for _,t in sites}:
        raise UnsupportedLeaf("spawn dependencies")
    return tuple(code), tuple(sites), ebbr, layout


def compile_spawn(calls, size, edges, signature, cells, alloc):
    code, sites, ebbr, header_plan = recognize(calls, size, edges)
    image = calls.image
    _, _, actor, body = actor_alloc.compile_tree(calls, actor_alloc.CREATE, 228, actor_alloc.NEW, private=True)
    table = header_plan.table
    ids = shapes(image, table, header_plan.cases//16)
    headers = [read(image, pointer(image, table+4*i), 10) for i in ids]
    dims = tuple((h[1]>>4,h[0]) for h in headers)
    d = PROBE_D-49

    def remap(pos):
        return pos-49 if PROBE_D-50 <= pos < PROBE_D else pos

    qs=tuple(map(remap,cells.layout.slots))
    rs=tuple(map(remap,alloc.layout.slots))
    other=(0x436c,0x467a,0x467c,*range(PROBE_D+14,PROBE_D+18,2),
           *range(d-50,d+49,2),*range(0x112e,0x11a6,2),*range(0x289e,0x2e02,2),
           *range(0x31d0,0x3248,2),*range(0x332a,0x341a,2),*range(0x1a4a,0x1a86,2))
    slots=tuple(dict.fromkeys((*actor.slots,*qs,*rs,*other)))
    if set(slots).intersection(pos+1 for pos in slots):
        raise UnsupportedLeaf("overlapping spawn words")
    plan = SpawnPlan("spawn", slots, False, False, (SHAPES*4+1)*16, (), table, ids, dims, actor.table)
    c = plan.records(image)
    qa = cells.layout.constants(image)
    aa = actor.constants(image)
    if len(plan.constants(image))+len(slots) > 4400:
        raise UnsupportedLeaf("spawn frame extent")
    offset = slots.index

    def copy(name, items, give=False):
        i, lines = 0, []
        while i < len(items):
            j, idx = i, offset(items[i])
            i += 1
            while i < len(items) and offset(items[i]) == idx+i-j:
                i += 1
            lhs, rhs = f'{name}[{j+3}+k]', f'w[{idx}+k]'
            if give:
                lhs, rhs = rhs, lhs
            lines.append(f'for (unsigned k=0;k<{i-j};++k) {lhs}={rhs};')
        return '\n    '.join(lines)

    def field(pos):
        return f'w[{offset(pos)}+id]'

    def head(pos):
        return f'w[{offset(pos)}]'

    def dp(pos):
        return f'u[{pos}]=t;u[{pos+1}]=t>>8;'

    text = body+cells.body.replace(cells.signature, "static "+cells.signature)+"static "+alloc.body+signature+f"""
{{
    uint16_t *w=out+3, *s=w+{offset(d-50)};
    const uint16_t *rom=w+{len(slots)}, *tiles=rom+{len(c)};
    uint8_t *u=(uint8_t*)(w+{offset(d)});
    uint16_t t,a,x=second,y=third;
    if(first==65535u && {head(0x436c)}) {{
        t=third;{dp(4)}{dp(47)}
        t=second;{dp(45)}
        t=first;{dp(43)}
        t=x={head(PROBE_D+14)};{dp(39)}
        t=y={head(PROBE_D+16)};{dp(41)}
        out[0]=x;out[1]=y;out[2]=1;a=0;return a;
    }}
    if (first==65535 || second>255 || (third!=65535 && third>=16)) return 65535u;
    const uint16_t *h=rom;
    for(unsigned shape=0;h[0]!=first;++shape) {{
        if (shape>=16) return 65535u;
        if (tiles-h<13 || (h[12]&255u)>32 || 13u+(h[12]&255u)*5u>(unsigned)(tiles-h)) return 65535u;
        h+=13+(h[12]&255u)*5;
        if (tiles-h<13) return 65535u;
    }}
    const uint8_t *hdr=(const uint8_t*)(h+6), *pattern=(const uint8_t*)(h+12);
    uint16_t count=pattern[0],width=hdr[1]>>4,height=hdr[0];
    if (h[5]!=hdr[2] || !count || count>32 || (unsigned)(tiles-h)<13u+count*5u || pattern[1]>count ||
        count!=((width+1u)/2u)*((height+1u)/2u)) return 65535u;
    uint16_t Q[{3+len(qs)+len(qa)}], R[{3+len(rs)}], W[{len(actor.slots)}], O[3]={{0,0,0}};
    {copy('Q',qs)}
    Q[2]=0;
    for(unsigned i=0;i<88;++i)Q[{3+len(qs)}+i]=tiles[i];
    Q[{3+qs.index(d-16+6)}]=h[1];Q[{3+qs.index(d-16+8)}]=h[2];
    Q[{3+qs.index(d-16+10)}]=h[1];Q[{3+qs.index(d-16+12)}]=h[2];Q[{3+qs.index(d-2)}]=first;
    uint16_t slot=rule_c01c52(width,height,third,Q);
    if(slot>=88u||slot+count>88u) return 65535u;
    {copy('R',rs)}
    R[2]=0;
    {''.join(f'R[{3+rs.index(p)}]=Q[{3+qs.index(p)}];' for p in rs if p in qs)}
    uint16_t pos=rule_c01a9d(count*10,Q[0],Q[1],R);
    if (pos+10u*count>896u) return 65535u;
    for(unsigned i=0;i<{len(actor.slots)};++i)W[i]=w[i];
    W[{offset(0xa4a)}]=1;W[{offset(0xa4c)}]=third==65535?0:third;W[{offset(0xa4e)}]=third==65535?22:third+1;
    uint16_t id=rule_c09321(second,{head(PROBE_D+14)},{head(PROBE_D+16)},O,W,tiles+88);
    if(id>=16 || (O[2]&257u)) return 65535u;
    for(unsigned i=0;i<{len(actor.slots)};++i)w[i]=W[i];
    {copy('Q',qs,True)}
    {copy('R',rs,True)}
    if(third==65535) {{
        uint8_t *owner=(uint8_t*)(w+{offset(0x4a00)});
        for(unsigned i=0;i<88;++i)if(owner[i]==255u)owner[i]=128u|id;
    }}
    {head(0x467a)}=width;{head(0x467c)}=height;
    uint16_t *bd=s+12; uint8_t *dst=(uint8_t*)(w+{offset(0x467e)});
    bd[1]=bd[11]=count;bd[2]=slot;bd[3]=h[3]+2;bd[4]=h[4];bd[10]=2;bd[12]=hdr[3];
    x=pos;
    const uint8_t *src=pattern+2;
    for(unsigned row=0;row<2;++row)for(bd[9]=0;bd[9]<count;++bd[9]){{
        uint16_t tile=tiles[{len(qa)+len(aa)}+slot+bd[9]];
        bd[0]=(hdr[3]<<8)|(tile>>8);bd[7]=tile;bd[8]=x+1;
        dst[x]=src[0];dst[x+1]=tile;dst[x+2]=(src[2]&254u)|hdr[3]|(tile>>8);
        dst[x+3]=src[3];dst[x+4]=src[4];x+=5;src+=5;bd[3]+=5;
    }}
    if(third==65535){{bd[6]=255;bd[12]=65535;}}
    u[0]=u[22]=pattern[1];
    t=id;{dp(2)}t=count-pattern[1];{dp(4)}
    t=h[1]+2;{dp(23)}
    t=h[2];{dp(8)}{dp(25)}{dp(20)}{dp(37)}
    t=h[3];{dp(10)}{dp(14)}
    t=h[4];{dp(12)}{dp(16)}
    t=h[1];{dp(6)}{dp(18)}{dp(35)}
    t=id*2;{dp(27)}{dp(29)}
    t=pos;{dp(31)}t=slot;{dp(33)}
    t={head(PROBE_D+14)};{dp(39)}
    t={head(PROBE_D+16)};{dp(41)}
    t=first;{dp(43)}t=second;{dp(45)}t=third;{dp(47)}
    {field(0x112e)}=0x467eu+pos; {field(0x116a)}=126;
    {field(0x2916)}=5*count; {field(0x2952)}=slot;
    {field(0x298e)}=0x4000+tiles[slot]+256*(height&1);
    {field(0x2a7e)}=2*hdr[1]; {field(0x2aba)}=height;{field(0x2a42)}=hdr[8];
    {field(0x2cd6)}=first;{field(0x2a06)}=h[2];{field(0x29ca)}=h[1]+9;
    {field(0x2b6e)}=hdr[2];{field(0x3366)}=hdr[4];{field(0x33a2)}=hdr[5];
    {field(0x33de)}=hdr[6];{field(0x1a4a)}=hdr[7];{field(0x332a)}=h[11];
    {field(0x2be6)}=(pattern[1]<<8)|(count-pattern[1]);
    {field(0x2d4e)}={field(0x2d12)}={field(0x2c9a)}={field(0x289e)}=65535;
    {field(0x2baa)}={field(0x2dc6)}={field(0x2d8a)}={field(0x2c5e)}={field(0x2b32)}=0;
    {field(0x2af6)}={field(0x28da)}=0;
    {field(0x31d0)+'='+field(0x320c)+'=0;' if ebbr else ''}
    a=id;out[0]=id*2;out[1]=1;out[2]=1;
    return a;
}}
"""
    return code, sites, plan, text
