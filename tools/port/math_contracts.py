from dataclasses import dataclass

from tools.port.native_leaf import UnsupportedLeaf
from tools.port.queue_contracts import path
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


DIVIDE, REMAINDER, SHIFT, SCALE = 0xc0912c, 0xc0922b, 0xc09262, 0xc20f58
KINDS = {DIVIDE: "divide8", REMAINDER: "remainder8", SHIFT: "signed_shift8", SCALE: "scale_pair"}


@dataclass(frozen=True)
class MathPlan(Plan):
    def sample(self, n, a, x, inputs):
        if self.kind == "scale_pair":
            flag = inputs[0] if n & 16 else inputs[0] & 0xff00
            inputs = (flag, *inputs[1:])
        if self.kind in ("divide8", "remainder8"):
            a = (a & 0xff00) | ((n//16 + 17*(n%16)) & 255)
        return a, x, inputs

    def invalid(self):
        if self.kind != "scale_pair":
            yield 0, 256, (0xaaaa,)*len(self.slots)


def recognize(calls, address, size, edges):
    byte = address in (DIVIDE, REMAINDER)
    caller = address == SCALE
    if calls.contracts[address] != {("JSR" if caller else "JSL", byte, not caller)}:
        raise UnsupportedLeaf("math entry")
    effects = ()
    slots = ()
    if byte:
        code, end = path(calls, DIVIDE, [
            ("STA","absl",0x4204), ("LDA","immm",0), ("STA","absl",0x4205),
            ("TYA","imp",0), ("STA","absl",0x4206), *[("NOP","imp",0)]*6,
            ("LDA","absl",0x4216), ("TAY","imp",0), ("LDA","absl",0x4214),
            ("RTL","imp",0)], m8=True, x8=True)
        effects = tuple((pc,v) for pc,op,_,v in code if op == "STA")
        if address == REMAINDER:
            if calls.contracts[DIVIDE] != {("JSL", True, True)}:
                raise UnsupportedLeaf("divider ABI")
            code, end = path(calls, address, [
                ("JSL","absl",DIVIDE), ("TYA","imp",0), ("RTL","imp",0)], m8=True, x8=True)
    else:
        slots = (PROBE_D+6, PROBE_D+8)
        code, end = path(calls, SHIFT, [
            ("LDA","dp",8), ("BPL","rel8",6), ("BMI","rel8",13),
            ("LSR","dp",8), ("ROR","dp",6), ("DEY","imp",0), ("BPL","rel8",249),
            ("RTL","imp",0), ("SEC","imp",0), ("ROR","dp",8), ("ROR","dp",6),
            ("DEY","imp",0), ("BPL","rel8",248), ("RTL","imp",0)], x8=True)
        if caller:
            slots = (0x9695, 0x9627, 0x9629, PROBE_D-8, PROBE_D-6, PROBE_D+6, PROBE_D+8)
            if calls.contracts[SHIFT] != {("JSL", False, True)}:
                raise UnsupportedLeaf("signed shift ABI")
            load = [("LDA","abs",0x9627), ("STA","dp",6), ("LDA","abs",0x9629), ("STA","dp",8)]
            store = [("LDA","dp",6), ("STA","dp",20), ("LDA","dp",8), ("STA","dp",22)]
            code, end = path(calls, address, [
                ("REP","imm8",49), ("PHD","imp",0), ("TDC","imp",0), ("ADC","immm",0xfff2),
                ("TCD","imp",0), ("LDA","abs",0x9695), ("AND","immm",255), ("BEQ","rel8",28),
                ("SEP","imm8",16), ("LDY","immx",1), *load, ("JSL","absl",SHIFT),
                *store, ("BRA","rel8",18), *load, *store, ("REP","imm8",16),
                ("PLD","imp",0), ("RTS","imp",0)])
    sites = tuple((pc,v) for pc,op,_,v in code if op == "JSL")
    if end != address+size or set(edges) != {target for _, target in sites}:
        raise UnsupportedLeaf("math extent or dependency")
    for pc, target in sites:
        i = calls.insns[pc-0xc00000]
        if not i.x or i.m != byte or i.target != target-0xc00000:
            raise UnsupportedLeaf("math call width or target")
    return MathPlan(KINDS[address], slots, False, False, 4096, ()), tuple(code), sites, effects


def emit(plan, signature):
    if plan.kind == "scale_pair":
        return signature+"""
{
    (void)first;
    uint16_t *w=out+3, lo=w[1], hi=w[2];
    out[2]=1;
    if (w[0]&255u) {
        out[2]=lo&1u;
        lo=(lo>>1)|((uint32_t)hi<<15);
        hi=(hi>>1)|(hi&32768u);
        second&=255u; third=255;
    }
    w[3]=w[5]=lo;
    uint16_t a=w[4]=w[6]=hi;
    out[0]=second; out[1]=third;
    return a;
}
"""
    guard = signature+"\n{\n    if (second>255u || third>255u) return 65535u;\n"
    if plan.kind == "signed_shift8":
        return guard+"""
    (void)first;
    uint16_t a=out[4], carry=out[2]&1u;
    uint32_t bits=((uint32_t)a<<16)|out[3];
    while ((third=(third-1u)&255u)<128u) {
        carry=bits&1u;
        bits=(bits>>1)|(bits&0x80000000u);
    }
    out[3]=bits; out[4]=bits>>16;
    out[0]=second; out[1]=third; out[2]=128u|(out[2]&64u)|carry;
    return a;
}
"""
    result = "rem" if plan.kind == "remainder8" else "(third ? dividend/third : 255u)"
    return guard+f"""
    uint16_t dividend=first&255u, rem=third ? dividend%third : dividend;
    uint16_t value={result};
    out[3]=dividend; out[4]=0; out[5]=third;
    out[0]=second; out[1]=rem; out[2]=(out[2]&65u)|(value&128u)|(!value<<1);
    uint16_t a=(first&65280u)|value;
    return a;
}}
"""
