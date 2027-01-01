from dataclasses import dataclass

from tools.port.native_leaf import UnsupportedLeaf
from tools.port.queue_contracts import path
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


POP, INSERT, ACTION = 0xc09d03, 0xc099dd, 0xc097dc
LINKS = tuple(range(0x125a, 0x12e6, 2))
SCRIPT = (PROBE_D+128, PROBE_D+130, *range(0x3000, 0x3010, 2))
NODES = (0xa54, 0xa58, PROBE_D+138, PROBE_D+148, *range(0x125a, 0x1516, 2), *SCRIPT)


@dataclass(frozen=True)
class ActionPlan(Plan):
    def sample(self, n, a, x, inputs):
        row = n//16
        words = list(inputs)
        if self.kind != "action_pair":
            index = row%71
            words[0] = 65535 if index == 70 else 2*index
            if index < 70:
                words[self.slots.index(0x125a+2*index)] = (65535, (2*index+2)%140, 0x8000)[row//71]
            if self.kind == "action_pop":
                return a, x, tuple(words)
            words[2] = (2*index+4)%140
        words[-10:-8] = [0x3000,0x7e]
        if self.kind == "action_pair":
            offset = row%13
            i = len(words)-8+offset//2
            shift = 8*(offset%2)
            words[i] = (words[i] & ~(255<<shift)) | ((row//13)<<shift)
        return a, x, tuple(words)

    def invalid(self):
        a, x, good = self.sample(0, 0, 0, [0]*len(self.slots))
        if self.kind != "action_pair":
            for head in (1,140):
                yield a,x,(head,*good[1:])
        if self.kind != "action_pop":
            yield a,x,(*good[:-9],0x7f,*good[-8:])
            if self.kind == "action_pair":
                yield a,x,(*good[:-6],0x0800,*good[-5:])
            else:
                yield a,x,(*good[:2],140,*good[3:])


def dispatch(calls, address):
    ins = calls.insns.get(0x952b)
    if not ins or ins.m or ins.x or address >> 16 != 0xc0:
        raise UnsupportedLeaf("action dispatch widths")
    path(calls, 0xc09529, [("ASL","imp",0), ("TAX","imp",0), ("JSR","absindx",0x9558)])
    if not any(calls.image[pos:pos+2] == (address & 65535).to_bytes(2, "little")
               for pos in range(0x9558, 0x95e2, 2)):
        raise UnsupportedLeaf("missing action table entry")


def recognize(calls, address, size, edges):
    if address != POP:
        dispatch(calls, address)
    if calls.contracts[address] != {("JSR",False,False)} and (
            address == POP or calls.contracts[address]):
        raise UnsupportedLeaf("action caller width")
    if address == ACTION and not edges:
        code, end = path(calls, ACTION, [
            ("LDA","dpindly",128), ("AND","immm",255), ("ASL","imp",0), ("TAX","imp",0),
            ("INY","imp",0), ("LDA","dpindly",128), ("STA","absx",0x1a02),
            ("STZ","absx",0x1a12), ("INY","imp",0), ("INY","imp",0), ("RTS","imp",0)])
        plan = ActionPlan("action_pair", (*range(0x1a02,0x1a22,2), *SCRIPT), False, False, 8*13*16, ())
    else:
        code, end = path(calls, POP, [
            ("LDY","abs",0xa54), ("BPL","rel8",2), ("SEC","imp",0), ("RTS","imp",0),
            ("LDA","absy",0x125a), ("STA","abs",0xa54), ("CLC","imp",0), ("RTS","imp",0)])
        plan = ActionPlan("action_pop", (0xa54,*LINKS), False, True, 71*3*16, ())
        if address != POP:
            code, end = path(calls, INSERT, [
                ("STY","dp",148), ("JSR","abs",POP&65535), ("BCS","rel8",37), ("STY","abs",0xa58),
                ("LDX","dp",138), ("LDA","absx",0x125a), ("STA","absy",0x125a), ("TYA","imp",0),
                ("STA","absx",0x125a), ("TYX","imp",0), ("STZ","absx",0x12e6), ("STZ","absx",0x1372),
                ("LDY","dp",148), ("LDA","dpindly",128), ("STA","absx",0x13fe), ("LDA","dp",130),
                ("STA","absx",0x148a), ("INY","imp",0), ("INY","imp",0), ("RTS","imp",0),
                ("LDY","dp",148), ("INY","imp",0), ("INY","imp",0), ("RTS","imp",0)])
            plan = ActionPlan("action_insert", NODES, False, True, 71*3*16, ())
        if address == ACTION:
            code, end = path(calls, ACTION, [
                ("JSR","abs",INSERT&65535), ("BCS","rel8",5), ("LDA","dpindly",128),
                ("STA","absx",0x148a), ("INY","imp",0), ("RTS","imp",0)])
            plan = ActionPlan("action_long", NODES, False, True, 71*3*16, ())
    sites = tuple((pc,0xc00000+v) for pc,op,_,v in code if op == "JSR")
    if end != address+size or set(edges) != {target for _,target in sites}:
        raise UnsupportedLeaf("action inventory")
    return plan, tuple(code), sites


def emit(plan, signature):
    slot = plan.slots.index
    code = signature+"""
{
    uint16_t *w=out+3, a=first, x=second, y=third, c=0;
"""
    if plan.kind == "action_pop":
        return code+"""
    y=w[0];
    if (y&32768u) c=1;
    else {
        if (y>=140u || (y&1u)) return 65535u;
        a=w[0]=w[1+y/2];
    }
    uint16_t value=c ? y : a;
    out[0]=x; out[1]=y; out[2]=(out[2]&64u)|c|((value>>8)&128u)|(!value<<1);
    return a;
}
"""
    code += f"""
    if (w[{slot(PROBE_D+128)}]!=0x3000 || (w[{slot(PROBE_D+130)}]&255u)!=126u || y>12u)
        return 65535u;
    const uint8_t *p=(const uint8_t*)(w+{slot(0x3000)})+y;
"""
    if plan.kind == "action_pair":
        code += """
    if (*p>=8u) return 65535u;
    x=2*(*p); a=p[1]|(p[2]<<8);
    w[*p]=a; w[8+*p]=0; y+=3;
"""
    else:
        code += f"""
    uint16_t head=w[0], prev=w[2];
    if (head&32768u) c=1;
    else {{
        if (head>=140u || prev>=140u || ((head|prev)&1u) || head==prev) return 65535u;
        uint16_t i=head/2, *links=w+{slot(0x125a)};
        w[0]=links[i]; w[1]=x=head;
        links[i]=links[prev/2]; links[prev/2]=head;
        w[{slot(0x12e6)}+i]=w[{slot(0x1372)}+i]=0;
        w[{slot(0x13fe)}+i]=p[0]|(p[1]<<8);
        a={"p[2]|(p[3]<<8)" if plan.kind=="action_long" else f"w[{slot(PROBE_D+130)}]"};
        w[{slot(0x148a)}+i]=a;
    }}
    w[3]=y; y+=2;
"""
        if plan.kind == "action_long":
            code += "    ++y;\n"
    return code+"""
    out[0]=x; out[1]=y; out[2]=(out[2]&64u)|c;
    return a;
}
"""
