"""Isolated sprite cell allocation, including the queued bank-zero copies."""
from dataclasses import dataclass
from hashlib import sha256

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port import queue_contracts, window_calls
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import PROBE_D


CELLS, RESERVE, MULTIPLY, COPY, WRITER = 0xc01c52, 0xc01b96, 0xc09032, 0xc08616, 0xc0865f
SPANS = {
    CELLS: (230, "20569f2f01c93fe1113cb8c70e0ceedb0ffc516a608f0e8ade408af93e89b524"),
    RESERVE: (123, "171b116a4ac41f7b40d79cb8110522cb4ab22a30ee8277e61a620848dbac4f63"),
    MULTIPLY: (84, "86c5abe38059737f10fc6b494306f190639b7bf6d15e8a889b261c1bc73459c6"),
}


@dataclass(frozen=True)
class CellPlan(window_calls.Plan):
    @property
    def columns(self):
        return ((0xc42f8c, 2, 0, 2, 88),)

    def sample(self, n, a, x, inputs):
        row = n//16
        a, x = row%9, row//9
        count = ((a+1)//2)*((x+1)//2)
        start = (0, 7, 56, 88-count)[n%4]
        words = list(inputs)
        head = 8*(n%32)
        words[0] = head | (((head+128)&255)<<8)
        words[1] &= ~128
        words[6] = min(n%64, 4608-128*count)
        pos = self.slots.index(0x4a00)
        for i in range(88):
            shift = (i%2)*8
            byte = 0 if n%8 != 7 and start <= i < start+count else 1
            words[pos+i//2] = words[pos+i//2]&~(255<<shift) | (byte<<shift)
        return a, x, tuple(words)

    def invalid(self):
        _, _, good = self.sample(16*(9+1), 0, 0, [0]*len(self.slots))
        yield 9, 1, good
        yield 1, 17, good
        # Force the second enqueue to block, after allocation and first copy.
        for slot, value in ((0, 16<<8), (0, 1), (1, 128), (6, 4608-64), (6, 65535)):
            words = list(good)
            words[slot] = value
            yield 1, 1, tuple(words)

    def visits(self, a, x, inputs):
        # Predict writer visits from the input, not the generated result.
        if not ((a|x)&1):
            return 0
        count = ((a+1)//2)*((x+1)//2)
        if not count:
            return 0
        start = self.slots.index(0x4a00)
        data = b"".join(v.to_bytes(2, "little") for v in inputs[start:start+44])
        pos = data.find(bytes(count))
        return 0 if pos < 0 else 2*((pos%8+count+7)//8)


def compile_cells(calls, size, edges, signature):
    if (size != 230 or set(edges) != {MULTIPLY, RESERVE, COPY} or
            any(calls.contracts[pc] != {("JSL", False, False)} for pc in SPANS)):
        raise UnsupportedLeaf("cell allocator ABI")
    for pc, (length, digest) in SPANS.items():
        pos = pc-0xc00000
        if sha256(calls.image[pos:pos+length]).hexdigest() != digest:
            raise UnsupportedLeaf("cell allocation dependency changed")
    # Two M8 queue calls exit M16. Check the traced instructions at their
    # actual widths; a single-width linear sweep cannot establish this ABI.
    code, sites = [], []
    pos = CELLS-0xc00000
    while pos < CELLS-0xc00000+size:
        ins = calls.insns.get(pos)
        if (not ins or ins.x or calls.image[pos] != ins.op or OPCODES[ins.op] != (ins.mnem, ins.mode)
                or operand_size(ins.mode, ins.m, ins.x)+1 != ins.size
                or int.from_bytes(calls.image[pos+1:pos+ins.size], "little") != (ins.operand or 0)):
            raise UnsupportedLeaf("cell allocation decode")
        code.append((pos+0xc00000, ins.mnem, ins.mode, ins.operand or 0))
        if ins.mnem == "JSL":
            if ins.target != ins.operand-0xc00000 or ins.m != (ins.operand == COPY):
                raise UnsupportedLeaf("cell allocation call ABI")
            sites.append((pos+0xc00000, ins.operand))
        pos += ins.size
    if (pos != CELLS-0xc00000+size or code[-1][1] != "RTL"
            or [pc for _, pc in sites] != [MULTIPLY, RESERVE, COPY, COPY]):
        raise UnsupportedLeaf("cell allocation calls")
    leaf, block = calls.fragments(RESERVE, 123, ())
    alloc, short, body = window_calls.compile_window(calls, leaf, private=True, fragments=block)
    if short or alloc.kind != "character_run":
        raise UnsupportedLeaf("cell reservation")
    queue, _, _ = queue_contracts.recognize(calls, COPY, 48, [WRITER])
    sig = "static uint16_t leaf_c08616(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)"
    copy = queue_contracts.emit(queue, sig).replace("return 65535u;", "{out[2]=256; return 65535u;}")
    d = PROBE_D-30
    slots = (*queue.slots[:-2], *range(PROBE_D-50, PROBE_D, 2), 0xb0,0xb2,0xb4,0xb6,0xc4,
             *range(0x49fe, 0x4a5a, 2))
    plan = CellPlan("cell_alloc", slots, False, False, 9*17*16, ((0,8),))
    plan.constants(calls.image)

    def nested(pc, words):
        lines = []
        window_calls.emit_nested(lines.append, pc, words, slots, 0, d, "return 65535u;")
        return "\n    ".join(lines)

    # The rounded product fits in one byte. Odd dimensions queue two
    # descriptors per touched eight-cell row. No DMA or queue waiting.
    text = body.replace("rule_c01b96","leaf_c01b96")+copy+signature+f"""
{{
    if (first>8u || second>16u) return 65535u;
    uint16_t w[{len(slots)}];
    for (unsigned i=0;i<{len(slots)};++i) w[i]=out[i+3];
    uint16_t *d=w+{slots.index(d)}, *m=w+{slots.index(0xb0)};
    const uint16_t *tiles=out+{3+len(slots)};
    uint16_t a, x=third,y,c=0,z=0,v=0,n=0;
    d[2]=first; d[13]=second; d[14]=third;
    m[2]=d[12]=(second+1u)&~1u; m[3]=d[1]=(first+1u)&~1u;
    m[0]=m[2]*m[3]; m[1]=0; ++m[4];
    a=d[11]=m[0]>>2; y=third;
    {nested(RESERVE, tuple(p-30 if p<PROBE_D else p for p in alloc.slots))}
    d[10]=a;
    if (a<32768u && ((first|second)&1)) {{
        if (a+d[11]>88u || w[6]>4608u || (w[0]&0x0707u)) return 65535u;
        d[2]=a;
        for (;;) {{
            d[1]=d[9]=d[10]+d[11];
            if (d[2]>=d[9]) break;
            d[12]=8-(d[2]&7);
            if (d[12]>d[9]-d[2]) d[12]=d[9]-d[2];
            d[1]=d[12]<<6;
            d[3]=0xbe8; d[4]=196; d[5]=0x2f8c+2*d[2];d[6]=196;
            for (uint16_t i=0;i<2;++i) {{
                d[7]=d[3]; d[8]=d[4]; x=d[1]; a=3; y=tiles[d[2]]+0x4000+256*i;
                {nested(COPY, (*queue.slots[:-2],d+14,d+16))}
            }}
            d[2]+=d[12];
        }}
    }}
    a=d[10];
    for (unsigned i=0;i<{len(slots)};++i) out[i+3]=w[i];
    out[0]=x; out[1]=y; out[2]=1;
    return a;
}}
"""
    return tuple(code), tuple(sites), plan, text
