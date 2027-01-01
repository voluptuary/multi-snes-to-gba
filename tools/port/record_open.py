"""Isolated allocation, reuse, and clearing of checked text-window records."""
from dataclasses import dataclass
from hashlib import sha256

from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


OPEN, CLEAR = 0xc104ee,0xc10f40
SPANS = ((0xc44e4d,20),(0xc44af7,67),(0xc45e96,56),(0xc44e44,9),(0xc09032,84),(0xc08ff7,59))
EXTRA = ((0xc07c5b,47),(0xc11383,10),(0xc10301,35),(0xc3e4ef,50),(0xc3e7e3,107))
DIGESTS = {
    OPEN: ("c4b58f5a2564dd380d8f3ddbc2c0ff0ece7a1698ef918aa495cdeb63c057d064",
           "52d8e867ada5784082c9a729102996da1c9a43ad20c22181a7900f53437c4cc4"),
    CLEAR: ("4db165e967ec0fe3229936ff716977dfa7ebcefa23d149bccd9615ae5e992b4c",
            "516b40927e7b6b341a5aa59c8e8fb7bc6b2384cc7e4534517884a3fc19a6e16f")}
SLOTS = (*range(PROBE_D-26,PROBE_D,2),0xb0,0xb2,0xb4,0xb6,0xc4,*range(0x119a,0x11a6,2),
         *range(0x1ad6,0x1b56,2),0x5d58,*range(0x5e7c,0x7e00,2),
         *range(0x8650,0x88e4,2),*range(0x88e4,0x88fc,2),*range(0x894e,0x895a,2),
         *range(0x89d4,0x8b16,2),0x9623,0x9652,0x9654,*range(0x9d22,0x9d44,2),
         *range(0x9e23,0x9e2d,2))


@dataclass(frozen=True)
class RecordPlan(Plan):
    @property
    def columns(self):
        return ((0xc43915,1026,0,1026,1),(0xc44ad7,32,0,32,1),(self.table,8,0,8,11))

    def sample(self,n,a,x,inputs):
        row = n//16
        sel,scenario = row%11,row//11
        rec = n%8
        w = list(inputs)
        def put(addr,value):
            pos = self.slots.index(addr if addr in self.slots else addr-1)
            if self.slots[pos] == addr:
                w[pos] = value
            else:
                w[pos] = (w[pos]&255)|((value&255)<<8)
                w[pos+1] = (w[pos+1]&65280)|(value>>8)
        opening = self.kind == "open_record"
        create = opening and scenario>=2
        mapped = 65535 if create else rec
        if self.packed:
            j = self.slots.index(0x88e4)+sel//2
            shift = (sel&1)*8
            w[j] = (w[j]&~(255<<shift))|((mapped&255)<<shift)
        else:
            put(0x88e4+sel*2,mapped)
        for i in range(8):
            put(0x8654+i*82,65535 if i==rec and create and scenario!=4 else i)
        put(0x88e0,65535 if scenario==2 else rec^1)
        put(0x88e2,65535 if scenario==2 else rec^1)
        base = 0x8650+rec*82
        put(base+10,sel+1)
        put(base+12,n%5)
        put(base+43,0 if scenario==1 else 65535)
        for i in range(8):
            put(0x89d6+i*45,i+1 if i<n%8 else 65535)
        put(base+53,0x5e7e+rec*1008)
        put(base+59,n%6)
        put(0x5d58,n%3)
        put(0x9e2b,0)
        put(0x9e27,(n%4)+46)
        for i in range(4):
            put(0x5e7e+rec*1008+2*i,(0,64,65,65535)[i])
        return (65535 if not opening and scenario==2 else sel),x,tuple(w)

    def invalid(self):
        _,_,good = self.sample(16*11,0,0,[0]*len(self.slots))
        yield 11,0,good
        for addr,value in ((0x9e2b,1),(0x865a,65535)):
            words = list(good)
            words[self.slots.index(addr)] = value
            yield 0,0,tuple(words)
        if self.kind=="open_record":
            words = list(good)
            words[self.slots.index(0x89d6)] = 0
            yield 0,0,tuple(words)


def recognize(calls,address,size,edges):
    opening = address==OPEN
    if calls.contracts[address]!={("JSR",False,False)} or size!=(671 if opening else 99):
        raise UnsupportedLeaf("record caller")
    for packed in (False,True):
        spans = [(address,size),*SPANS]
        if opening:
            spans.extend(EXTRA)
        if packed:
            spans.append((0xf89a7b,16))
            if opening:
                spans.append((0xf89a73,8))
        body = b"".join(calls.image[p-0xc00000:p-0xc00000+n] for p,n in spans)
        if sha256(body).hexdigest()==DIGESTS[address][packed]:
            break
    else:
        raise UnsupportedLeaf("unproven record dependency")
    code,sites = [],[]
    pc = address
    while pc<address+size:
        ins = calls.insns.get(pc-0xc00000)
        if not ins or ins.size<=0 or calls.image[pc-0xc00000]!=ins.op:
            raise UnsupportedLeaf("record decode")
        code.append((pc,ins.mnem,ins.mode,ins.operand or 0))
        if ins.mnem in ("JSR","JSL"):
            if ins.target is None:
                raise UnsupportedLeaf("record target")
            sites.append((pc,ins.target+0xc00000))
        pc+=ins.size
    if pc!=address+size or set(edges)!={target for pc,target in sites}:
        raise UnsupportedLeaf("record inventory")
    plan = RecordPlan("open_record" if opening else "clear_record",SLOTS,packed,True,
                      16*11*(5 if opening else 3),(),0xf89a8b if packed else 0xc3e250)
    return plan,tuple(code),tuple(sites)


def emit(plan,signature):
    opening = plan.kind=="open_record"
    slot = SLOTS.index
    frame = 22 if opening else 18
    code = signature+f"""
{{
    uint16_t *w=out+3, a=first, x=second, y=third, flags=1;
    uint16_t *d=w+{slot(PROBE_D-frame)}, *mapping=w+{slot(0x88e4)};
    uint16_t *records=w+{slot(0x8650)}, *mul=w+{slot(0xb0)};
    const uint8_t *table=(const uint8_t*)(out+{3+len(SLOTS)});
"""
    if not opening:
        code += "    if (first==65535u) goto done;\n"
    code += f"""
    if (first>10u) return 65535u;
    uint16_t id={"((uint8_t*)mapping)[first]" if plan.packed else "mapping[first]"};
"""
    if opening:
        code += f"""
    uint16_t *head=w+{slot(0x88e0)};
    if (id=={255 if plan.packed else 65535}u) {{
        for (id=0;id<8 && records[41*id+2]!=65535u;++id) {{}}
        if (id==8) {{
            d[10]=first; d[-1]=id; d[7]=65535u;
            {"" if plan.packed else "d[9]=0x88e4+2*first;"}
            x=7*82; y=82; a=65535u; goto done;
        }}
        if (*head!=65535u && (*head>=8 || head[1]>=8 || *head==id || head[1]==id)) return 65535u;
        uint16_t *r=records+41*id;
        const uint16_t *box=(const uint16_t*)(table+1058)+4*first;
        if (box[2]<2 || box[2]>34 || box[3]<2 || box[3]>34 || (box[2]-2)*(box[3]-2)>504
            || w[{slot(0x9e2b)}] || ((uint8_t*)r)[59]>5) return 65535u;
        d[-1]=d[7]=id;
        if (first==10) {{
            r[0]=65535u; r[1]=*head;
            if (*head==65535u) head[1]=id; else records[41*(*head)]=id;
            *head=id;
        }} else {{
            r[1]=65535u; r[0]=*head==65535u ? 65535u : head[1];
            if (*head==65535u) *head=id; else records[41*head[1]+1]=id;
            head[1]=id;
        }}
        r[2]=first;
        {"((uint8_t*)mapping)[first]" if plan.packed else "mapping[first]"}=id;
        r[3]=box[0]; r[4]=box[1]; r[5]=box[2]-2; r[6]=box[3]-2;
        d[5]={plan.table&65535}u+8*first+4; d[6]={plan.table>>16};
        uint16_t tile=0x5e7e + id*1008;
        ((uint8_t*)r)[53]=tile; ((uint8_t*)r)[54]=tile>>8;
        ++mul[4];
    }} else {{
        if (id>=8 || *head==65535u) return 65535u;
        uint8_t *r=(uint8_t*)(records+41*id);
        uint16_t *dims=records+41*id;
        if ((r[53]|(r[54]<<8))!=0x5e7e + 1008*id || dims[5]>32 || dims[6]>32
            || dims[5]*dims[6]>504 || r[59]>5 || w[{slot(0x9e2b)}]) return 65535u;
        uint8_t *nodes=(uint8_t*)(w+{slot(0x89d4)});
        uint16_t node=r[43]|(r[44]<<8), seen=0;
        while (node!=65535u) {{
            if (node>=8 || (seen&(1u<<node))) return 65535u;
            seen|=1u<<node;
            uint8_t *p=nodes+45*node;
            node=p[2]|(p[3]<<8);
        }}
        for (unsigned i=0;i<8;++i)
            if (seen&(1u<<i)) nodes[45*i]=nodes[45*i+1]=0;
        d[-1]=0x8650+82*id;
    }}
    d[10]=first;
    w[{slot(0x8958)}]=first;
"""
    else:
        code += f"""
    if (id>=8 || w[{slot(0x9e2b)}]) return 65535u;
    uint16_t *dims=records+41*id;
    uint8_t *bytes=(uint8_t*)dims;
    if ((bytes[53]|(bytes[54]<<8))!=0x5e7e + 1008*id || dims[5]>32 || dims[6]>32
        || dims[5]*dims[6]>504) return 65535u;
"""
    code += f"""
    uint16_t *r=records+41*id;
    uint8_t *p=(uint8_t*)r;
    d[8]=0x8650+82*id;
"""
    if opening:
        code += """
    d[9]=d[8]; d[3]=d[4]=0;
    r[7]=r[8]=0; p[18]=128;
    for (unsigned i=19;i<23;++i) p[i]=0;
    for (unsigned i=43;i<49;++i) p[i]=255;
    p[49]=p[51]=1; p[50]=p[52]=0;
    for (unsigned i=55;i<59;++i) p[i]=0;
"""
    code += f"""
    uint16_t start=p[53]|(p[54]<<8);
    uint16_t count=r[5]*r[6], *tiles=w+{slot(0x5e7e)}+504*id;
    mul[0]=count; mul[1]=0; mul[2]=r[6]; mul[3]=r[5]; ++mul[4];
    d[1]=0; d[7]=start+2*count;
    y=count ? d[7] : r[6];
    for (unsigned i=0;i<count;++i) {{
        uint16_t tile=tiles[i]&1023u;
        if (tile && tile!=64) d[-1]=tile;
        if (tile && tile!=64 && !table[tile]) {{
            uint16_t k=tile>>4;
            d[-2]=0x1ad6+2*k; d[-1]=tile&15;
            w[{slot(0x1ad6)}+k]&=((const uint16_t*)(table+1026))[tile&15];
        }}
        tiles[i]=64;
    }}
    uint16_t *rows=w+{slot(0x9e23)};
    uint8_t *marks=(uint8_t*)(w+{slot(0x9d22)});
    for (unsigned i=1;i<=32;++i) marks[i]=255;
    rows[0]=rows[1]=rows[3]=0;
    x=rows[2]+1; rows[2]=x<48 ? x : 0;
    w[{slot(0x9652)}]=w[{slot(0x9654)}]=0;
"""
    if opening:
        code += f"""
    if (p[59]) w[{slot(0x894e)}+p[59]-1]=65535u;
    p[59]=p[60]=0;
    w[{slot(0x9623)}]=(w[{slot(0x9623)}]&65280u)|1;
    a=0;
    if (w[{slot(0x5d58)}]) {{
        for (unsigned i=0;i<6;++i) w[{slot(0x119a)}+i]&=32767u;
        d[-1]=a=30; x=0x11a4;
    }}
"""
    else:
        code += "    a=255; flags=0; x=d[8]; r[7]=r[8]=0;\n"
    return code+f"""
done:
    out[0]=x; out[1]=y; out[2]=flags;
    return a;
}}
"""
