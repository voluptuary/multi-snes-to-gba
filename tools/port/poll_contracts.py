"""Bank-zero controller calls, isolated after the source wait completes.

These probes compare state transitions, not a scheduler or VBlank timing.
Only the source executes the waits. The two exit conditions are a completed
VBlank edge (or a pending latch) and auto-read no longer busy. The status
byte itself dies on the countdown path; only the clear carry survives LSR.
"""
from dataclasses import dataclass

from tools.port.native_leaf import UnsupportedLeaf, decode
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan, compile_window


@dataclass(frozen=True)
class VBlankPlan(Plan):
    """One real source NMI with idle queues, inhibited callback and no DMA."""

    def sample(self, n, a, x, inputs):
        w = list(inputs)
        row = n//16
        w[0] = (row*8 % 256)*257       # empty descriptor ring
        w[17] = 1                     # callback already busy
        w[20] &= 0xff00               # fade inactive
        w[22] &= 0xff00               # no pending OAM
        w[24] = 0                     # no palette DMA
        w[81] = (w[81]&255) | (0 if row&1 else 0xff00)
        w[82] = (w[82]&0xff00) | (32 if row&2 else 33)
        if row&4:                     # carry into the upper tick word
            w[83] |= 0xff00
            w[84] |= 255
        w[88] = (row&7)*257           # empty sound command queue
        return a, x, tuple(w)

    def invalid(self):
        _, _, valid = self.sample(0,0,0,[0]*len(self.slots))
        for pos, value in ((0,8), (17,0), (20,1), (22,1), (24,1), (88,1)):
            bad = list(valid)
            bad[pos] = value
            yield 0,0,tuple(bad)


def vblank_wait(calls, leaf):
    """A completed blanking wait, not a synthetic latch or timing model."""
    clear = leaf.start == 0xc08726
    if (leaf.start not in (0xc08726,0xc08744) or leaf.entry_m != (8,16)
            or not leaf.bare or leaf.ret != "RTL" or calls.edges[leaf.start]
            or calls.image[0xffea:0xffec] != b"\x47\x81"
            or calls.image[0x8147:0x814b] != b"\x5c\x70\x81\xc0"):
        raise UnsupportedLeaf("NMI entry contract")
    ops = [("SEP","imm8",32), ("LDA","immm",128), ("STA","abs",13)]
    if clear:
        ops += [("STZ","abs",31), ("STZ","abs",40)]
    ops += [("STZ","abs",43), ("LDA","abs",43), ("BEQ","rel8",-5)]
    if clear:
        ops += [("LDA","immm",0), ("STA","absl",0x420c)]
    ops += [("REP","imm8",48), ("RTL","imp",0)]
    if [i[1:] for i in decode(calls.image,leaf)] != ops:
        raise UnsupportedLeaf("unproven latch wait")
    # Compare the NMI's writes in instruction order, including both bytes
    # of each M16/X16 store. No disabled channel or unchanged byte omitted.
    effects = ((0xc08186,0x420c), (0xc0818b,0x2100), (0xc08223,0x2100),
               (0xc08228,0x2106), (0xc0822d,0x210b), (0xc0822d,0x210c),
               (0xc08235,0x2128), (0xc08235,0x2129))
    if clear:
        effects += ((0xc0873d,0x420c),)
    slots = (*range(0,176,2), 202, 0x9e2b)
    plan = VBlankPlan("blank_clear" if clear else "blank", slots, False, False, 512, ())
    body = leaf.signature.replace("leaf_", "rule_")+"""
{
    uint16_t *w=out+3, *events=w+90;
    uint8_t *p=(uint8_t*)w;
    if (p[0]!=p[1] || !w[17] || p[40] || p[44] || w[24] || p[176]!=p[177])
        return 65535u;
    uint16_t a=(first&65280u) | """+str(int(not clear))+"""u;
    p[13]=128; p[43]=1;
    """+("p[31]=0;" if clear else "")+"""
    ++p[2];
    w[89]=0; p[153]=p[154]=p[171]=p[172]=0;
    p[162]=p[164]=(p[163]==0 && p[164]==32) ? 34 : 32;
    p[161]=p[163]=0;
    if (!++p[167] && !++p[168] && !++p[169]) ++p[170];
    events[0]=0; events[1]=events[2]=128;
    events[3]=p[16]; events[4]=p[21]; events[5]=p[22];
    events[6]=255; events[7]=0;
    """+("events[8]=0;" if clear else "")+"""
    out[0]=second; out[1]=third; out[2]=(out[2]&65u)|(!(a&255u)<<1);
    return a;
}
"""
    return plan, effects, body


@dataclass(frozen=True)
class PollPlan(Plan):
    pad: Plan = None
    pad_entry: int = 0

    def sample(self, n, a, x, inputs):
        row = n//16
        w = list(inputs)
        pad = [0 if v == 0x4212 else w[self.slots.index(rebase(v))] for v in self.pad.slots]
        _, _, values = self.pad.sample(n, a, x, pad)
        for v, value in zip(self.pad.slots, values):
            if v != 0x4212:
                w[self.slots.index(rebase(v))] = value
        w[self.slots.index(30)] = (0, 16, 32, 128)[row % 4]
        w[self.slots.index(42)] |= 256
        if self.kind == "delay":
            a = 1 + row % 2
            # No second pending latch is supplied. Two ticks require
            # edge waits, and recording must not advance out of its span.
            if a == 2:
                w[self.slots.index(30)] = 0
                w[self.slots.index(123)] = 0x4000
                w[self.slots.index(129)] = 3
        return a, x, tuple(w)

    def invalid(self):
        _, _, valid = self.sample(0, 0, 0, [0]*len(self.slots))
        for key, value in ((123, 0), (129, 1), (135, 127), (133, 0)):
            words = list(valid)
            words[self.slots.index(key)] = value
            yield 1, 0, tuple(words)
        words = list(valid)
        words[self.slots.index(30)] = 16
        words[self.slots.index(42)] = 0
        yield 1, 0, tuple(words)
        if self.kind == "delay":
            for a in (0, 3, 65535):
                yield a, 0, valid
            words = list(valid)
            words[self.slots.index(129)] = 2
            yield 2, 0, tuple(words)


@dataclass(frozen=True)
class ClearPlan(PollPlan):
    """Seven-word row clear, including the sentinel path that skips polling."""

    def sample(self,n,a,x,inputs):
        a,x,values = super().sample(n,a,x,inputs)
        w = list(values)
        row = n//16
        w[self.slots.index(0x89ca)] = 65535 if row%8==7 else row%8
        w[self.slots.index(0x98a4)] = row//8
        return a,x,tuple(w)

    def invalid(self):
        yield from super().invalid()
        _,_,values = self.sample(0,0,0,[0]*len(self.slots))
        for addr in (0x89ca,0x98a4):
            w = list(values)
            w[self.slots.index(addr)] = 7
            yield 0,0,tuple(w)


def rebase(v):
    if PROBE_D+101 <= v <= PROBE_D+139:
        return v-PROBE_D
    if v in (0xa34, 0x436c) or 0x3000 <= v <= 0x3004 or 0x7ffe <= v <= 0x8002:
        return v
    raise UnsupportedLeaf("unbound bank-zero field")


def single_target(calls, leaf):
    sites = calls.edges[leaf.start]
    if len(sites) != 1 or not leaf.bare or leaf.ret != "RTL" or len(leaf.exits) != 1:
        raise UnsupportedLeaf("poll extent")
    return next(iter(sites.values()))


def compile_poll(calls, leaf):
    target = single_target(calls, leaf)
    delay = leaf.end-leaf.start == 14
    if delay:
        if leaf.entry_m != (16,) or [row[1:] for row in decode(calls.image, leaf)] != [
                ("TAX","imp",0), ("INC","abs",44), ("PHX","imp",0), ("JSL","absl",target),
                ("PLX","imp",0), ("DEX","imp",0), ("BNE","rel8",-12), ("RTL","imp",0)]:
            raise UnsupportedLeaf("poll loop")
        poll = calls.scan(target)
        target = single_target(calls, poll)
    else:
        poll = leaf
    if poll.entry_m != (8, 16) or [row[1:] for row in decode(calls.image, poll)] != [
            ("SEP","imm8",32), ("LDA","abs",30), ("AND","immm",176), ("BEQ","rel8",10),
            ("LDA","abs",43), ("BEQ","rel8",-5), ("STZ","abs",43), ("BRA","rel8",12),
            ("LDA","absl",0x4212), ("BMI","rel8",-6), ("LDA","absl",0x4212),
            ("BPL","rel8",-6), ("STZ","abs",43), ("PHD","imp",0), ("PEA","abs",0),
            ("PLD","imp",0), ("PHB","imp",0), ("PEA","abs",0), ("PLB","imp",0),
            ("PLB","imp",0), ("JSR","abs",target & 65535), ("PLB","imp",0),
            ("PLD","imp",0), ("REP","imm8",32), ("RTL","imp",0)]:
        raise UnsupportedLeaf("unproven polling boundary")
    child = calls.scan(target)
    code = decode(calls.image, child)
    if (child.entry_m != (8,) or len(child.exits) != 1 or
            [row[1:] for row in code[:4]] != [
                ("SEP","imm8",32), ("LDA","abs",0x4212), ("LSR","imp",0), ("BCS","rel8",-6)]
            or any(mode == "abs" and op != "JSR" and v >= 0x2000
                   for _, op, mode, v in code[4:])):
        raise UnsupportedLeaf("unproven auto-read wait")
    pad, short, body = compile_window(calls, child, private=True)
    if short or pad.kind != "repeat":
        raise UnsupportedLeaf("unproven pad routine")
    fields = {rebase(v) for v in pad.slots if v != 0x4212}
    fields.update((30, 42, 44))
    slots = tuple(sorted(fields))
    plan = PollPlan("delay" if delay else "poll", slots, False, False, 256,
                    ((1, 2),) if delay else (), pad=pad, pad_entry=target)
    # Keep the child frame private even across the second iteration. Its
    # synthetic status input is the ready value, not $7E:4212.
    sig = leaf.signature.replace("leaf_", "rule_")
    take, give = [], []
    for j, v in enumerate(pad.slots, 3):
        if v == 0x4212:
            take.append("0")
        else:
            i = slots.index(rebase(v))+3
            take.append(f"out[{i}]")
            give.append(f"out[{i}]=h[{j}];")
    mode, latch, ticks = (slots.index(v)+3 for v in (30, 42, 44))
    lines = [
        "uint16_t count="+("first;" if delay else "1;"),
        "if (!count || count>2) return 65535u;",
        f"if ((out[{mode}]&176u) && (count!=1 || !(out[{latch}]&65280u))) return 65535u;",
        f"if (count==2 && (out[{slots.index(123)+3}]&32768u)) return 65535u;",
        "uint16_t h[]={0,0,out[2],"+",".join(take)+"};",
        "uint16_t a=first;",
        "for (uint16_t i=count; i; --i) {",
        f"    a=rule_{target:06x}(a,second,third,h);",
        "    if (h[2]&256u) return 65535u;",
        "    third=h[1];",
        "}",
        f"out[{latch}]&=255u;",
        *give,
        "out[1]=h[1];",
    ]
    if delay:
        lines.extend([f"out[{ticks}]+=count;", "out[0]=0; out[2]=(h[2]&65u)|2u;"])
    else:
        lines.append("out[0]=h[0]; out[2]=h[2]&65u;")
    return plan, False, body+sig+"\n{\n    "+"\n    ".join(lines)+"\n    return a;\n}\n"
