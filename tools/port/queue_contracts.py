"""Queued (non-DMA) path through the shared, bank-zero descriptor writer."""
from dataclasses import dataclass

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port.native_leaf import UnsupportedLeaf, decode
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


@dataclass(frozen=True)
class QueuePlan(Plan):
    @property
    def base(self):
        return PROBE_D if self.kind == "enqueue" else 0

    def sample(self, n, a, x, inputs):
        words = list(inputs)
        row = n//16
        head = 8*(row%32)
        size = (0, 1, 0x11ff, 0x1200, 0x1201, 0xffff)[row//32]
        words[self.slots.index(self.base)] = head | (((head+16)&255)<<8)
        words[self.slots.index(self.base+13)] &= ~128
        words[self.slots.index(self.base+153)] = 1 if size < 0x1200 else 0
        pos = self.slots.index(self.base+145)
        words[pos] = (words[pos]&255) | ((size&255)<<8)
        words[pos+1] = (words[pos+1]&65280) | (size>>8)
        if self.kind in ("queue_x", "queue_y"):
            x = size
        return a, x, tuple(words)

    def invalid(self):
        _, _, good = self.sample(0, 0, 0, [0]*len(self.slots))
        for addr, value in ((0, 8<<8), (0, 1), (13, 128), (153, 0x1201)):
            words = list(good)
            words[self.slots.index(self.base+addr)] = value
            yield 0, 0, tuple(words)


def path(calls, pc, expected, m8=False, x8=False):
    """Check each contiguous fragment independently, including the shared tail."""
    code = []
    for op, mode, value in expected:
        at = pc-0xc00000
        ins = calls.insns.get(at)
        size = 1+operand_size(mode, m8, x8)
        if (not ins or (ins.mnem,ins.mode,ins.size) != (op,mode,size)
                or OPCODES[calls.image[at]] != (op,mode)
                or int.from_bytes(calls.image[at+1:at+size], "little") != value):
            raise UnsupportedLeaf("unproven queue path")
        code.append((pc,op,mode,value))
        pc += size
        if op in ("REP","SEP"):
            if value&32:
                m8 = op == "SEP"
            if value&16:
                x8 = op == "SEP"
    return code, pc


def recognize(calls, address, size, edges):
    if size == 127 and not edges:
        kind, target, sites, code = "enqueue", address, (), []
    else:
        if len(edges) != 1 or size not in (24,45,48):
            raise UnsupportedLeaf("queue extent")
        target = edges[0]
        kind = {24:"queue", 45:"queue_y", 48:"queue_x"}[size]
        if calls.contracts[address] != {("JSL", size != 24, False)}:
            raise UnsupportedLeaf("queue entry")
        tail = target-28
        code = []
        if size != 24:
            prefix = [("REP","imm8",48), ("STA","abs",145), ("STX","abs",146)]
            if size == 48:
                prefix += [("LDA","dp",14), ("STA","abs",148), ("LDA","dp",16),
                           ("STA","abs",150), ("STY","abs",151), ("JMP","abs",tail&65535)]
            else:
                prefix += [("STY","abs",148), ("LDA","dp",14), ("STA","abs",150),
                           ("LDA","dp",16), ("STA","abs",151)]
            code, end = path(calls, address, prefix, m8=True)
            if (size == 45 and end != tail) or (size == 48 and end > tail):
                raise UnsupportedLeaf("queue tail overlap")
        elif address != tail:
            raise UnsupportedLeaf("different queue tail")
        if address >> 16 != target >> 16:
            raise UnsupportedLeaf("queue bank")
        suffix, end = path(calls, tail, [
            ("PHP","imp",0), ("REP","imm8",32), ("SEP","imm8",16), ("PHD","imp",0),
            ("PEA","abs",0), ("PLD","imp",0), ("PHB","imp",0), ("LDY","immx",0),
            ("PHY","imp",0), ("PLB","imp",0), ("REP","imm8",16), ("JSR","abs",target&65535),
            ("PLB","imp",0), ("PLD","imp",0), ("PLP","imp",0), ("RTL","imp",0)])
        if end != tail+24:
            raise UnsupportedLeaf("queue return")
        code += suffix
        sites = ((tail+17,target),)
    child = calls.scan(target)
    body = decode(calls.image, child)
    if (child.entry_m != (16,) or child.ret != "RTS" or child.end != target+127
            or calls.edges[target] or len(child.exits) != 1):
        raise UnsupportedLeaf("descriptor writer ABI")
    # Negative mode branches into the immediate hardware path. Never
    # admit that path, nor a queue state requiring an interrupt to free space.
    prefix = [
        ("PHP","imp",0), ("PHY","imp",0), ("SEP","imm8",16), ("LDY","dp",13),
        ("BMI","rel8",62), ("LDA","dp",146), ("CLC","imp",0), ("ADC","dp",153),
        ("CMP","immm",4609), ("BCC","rel8",6), ("LDA","dp",153), ("BNE","rel8",-4),
        ("LDA","dp",146), ("STA","dp",153), ("LDY","dp",1), ("STY","dp",165),
        ("LDY","dp",0)]
    for i in range(0,8,2):
        prefix.extend([("LDA","dp",145+i), ("STA","absy",1024+i)])
    prefix += [("TYA","imp",0), ("CLC","imp",0), ("ADC","immm",8), ("TAY","imp",0),
               ("CPY","dp",165), ("BNE","rel8",4), ("CPY","dp",1), ("BEQ","rel8",-4),
               ("STY","dp",0), ("BRA","rel8",52)]
    if ([r[1:] for r in body[:len(prefix)]] != prefix or body[-4][0] != target+122 or
            [r[1:] for r in body[-4:]] != [
                ("REP","imm8",16), ("PLY","imp",0), ("PLP","imp",0), ("RTS","imp",0)]):
        raise UnsupportedLeaf("unproven descriptor stores")
    if not code:
        code = body
    base = PROBE_D if kind == "enqueue" else 0
    slots = (base,base+13,*range(base+145,base+155,2),base+165,*range(1024,1280,2))
    if size in (45,48):
        slots += (PROBE_D+14, PROBE_D+16)
    plan = QueuePlan(kind, slots, False, False, 3072, ())
    return plan, tuple(code), sites


def emit(plan, signature):
    # Queue fields: cursors, mode, four words of descriptor, load, saved
    # consumer, 32 eight-byte entries, optional two forwarded DP words.
    setup = ""
    if plan.kind in ("queue_x", "queue_y"):
        setup = """
    d0=(first&255u)|(second<<8);
    d1=(second>>8)|((uint16_t)SRC<<8);
    d2=(SRC>>8)|((uint16_t)MID<<8);
    d3=END;
    flags=(flags&65u)|((w[137]>>8)&128u)|(!w[137]<<1);
""".replace("SRC", "w[136]" if plan.kind == "queue_x" else "third").replace(
            "MID", "w[137]" if plan.kind == "queue_x" else "w[136]").replace(
            "END", "third" if plan.kind == "queue_x" else "w[137]")
    y = "third" if plan.kind == "enqueue" else "0"
    return signature+"""
{
    uint16_t *w=out+3, flags=out[2];
    uint16_t d0=w[2], d1=w[3], d2=w[4], d3=w[5];
    uint16_t head=w[0]&255u, tail=w[0]>>8, a=head+8u;
    (void)first; (void)third;
"""+setup+"""
    uint16_t load=w[6]+((d0>>8)|(d1<<8));
    if ((w[1]&128u) || (head&7u) || (a&255u)==tail || (load>4608u && w[6]))
        return 65535u;
    w[2]=d0; w[3]=d1; w[4]=d2; w[5]=d3;
    w[6]=load; w[7]=(w[7]&65280u)|tail;
    uint16_t *row=w+8+(head>>1);
    row[0]=d0; row[1]=d1; row[2]=d2; row[3]=d3;
    w[0]=(tail<<8)|(a&255u);
    out[0]=second&255u; out[1]="""+y+"""; out[2]=flags;
    return a;
}
"""
