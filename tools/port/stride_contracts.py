"""Bounded stride-product callers: match decoded operations, not routine PCs."""
from dataclasses import dataclass

from tools.port.native_leaf import UnsupportedLeaf, frame_setup
from tools.port.record_contracts import product
from tools.port.routine_probe import PROBE_D


@dataclass(frozen=True)
class Stride:
    kind: str
    step: int
    count: int
    base: int
    slots: tuple
    match_value: int = 0

    @property
    def preconditions(self):
        return {
            "search": "Entire fixed-length search table bound",
            "fill": "Entire fixed-length destination bound",
            "count": "A=$FFFF or acyclic chain of nodes 0..7 ending in $FFFF",
            "add": "A in 1..6",
            "lookup": "A in 1..6, X in 1..14",
        }[self.kind]

    @property
    def cases(self):
        return 16 * max(32, {"search": self.count+1, "lookup": 84,
                             "count": 65, "add": 96}.get(self.kind, 0))

    def invalid(self):
        w = [0]*len(self.slots)
        if self.kind in ("add", "lookup"):
            for a in (0, 7, 65535):
                yield a, 1, tuple(w)
            if self.kind == "lookup":
                for x in (0, 15, 65535):
                    yield 1, x, tuple(w)
        elif self.kind == "count":
            yield 8, 1, tuple(w)
            yield 0, 1, tuple(w)
            w[0] = 1
            yield 0, 1, tuple(w)
            w[1] = 8
            yield 0, 1, tuple(w)

    def sample(self, n, a, x, inputs):
        row = n // 16
        w = list(inputs)
        if self.kind == "search":
            hit = row % (self.count+1)
            for i in range(hit):
                if w[i] == self.match_value:
                    w[i] ^= 1
            if hit < self.count:
                w[hit] = self.match_value
        elif self.kind == "count":
            a = 65535 if row == 64 else row % 8
            if a != 65535:
                path = [(a+3*i) % 8 for i in range(1+row//8)]
                for node, successor in zip(path, path[1:]+[65535]):
                    w[node] = successor
        elif self.kind == "lookup":
            a, x = 1+row//14, 1+row%14
        elif self.kind == "add":
            a = 1+row%6
            for i, shift in enumerate((0, 2)):
                j = 3*(a-1)+i
                w[j] = (w[j] & 0xff00) | (0, 127, 128, 255)[(row//6 >> shift) & 3]
        return a, x, tuple(w)

    def emit(self, signature):
        c = [signature, "{", "    uint16_t *w = out+3;",
             "    (void)first; (void)second; (void)third;"]
        k, s = self.count, self.step
        if self.kind == "search":
            c += ["    unsigned i = 0;",
                  f"    while (i < {k}u && w[i] != {self.match_value}u) ++i;",
                  f"    w[{k}] = i;",
                  f"    out[0] = (i == {k}u ? i-1 : i)*{s}u; out[1] = {s};",
                  f"    out[2] = (i == {k}u || {self.match_value}u != 0);",
                  f"    return i == {k}u ? 65535u : i;"]
        elif self.kind == "fill":
            c += [f"    for (unsigned i=0; i<{k}u; ++i) w[i] = {self.base}u+i*{s}u;",
                  f"    out[0] = {2*(k-1)}; out[1] = {s}; out[2] = 1;",
                  f"    return w[{k}] = {k};"]
        elif self.kind == "count":
            c += ["    uint16_t seen=0, i=first, length=0;",
                  "    while (i != 65535u) {",
                  "        if (i >= 8u || (seen & (1u << i))) return 65535u;",
                  "        seen |= 1u << i; ++length; i=w[i];", "    }",
                  "    if (length) w[8]=length;",
                  f"    out[0]=length ? length : second; out[1]=length ? {s} : third;",
                  "    out[2]=1;", "    return length;"]
        elif self.kind == "add":
            c += ["    if (!first || first>6u) return 65535u;",
                  "    w += 3*(first-1);",
                  "    unsigned a=w[0]&255u, b=w[1]&255u, sum=a+b, low=sum&255u;",
                  "    w[2]=(w[2]&65280u)|low;",
                  f"    out[0]=(first-1)*{s}u; out[1]={s};",
                  "    out[2]=(low&128u)|((~(a^b)&(a^low)&128u)>>1)|(!low<<1)|(sum>>8);",
                  "    return (out[0]&65280u)|low;"]
        elif self.kind == "lookup":
            c += ["    if (!first || first>6u || !second || second>14u) return 65535u;",
                  "    unsigned j=second-1; w[42]=j;",
                  f"    out[0]={self.base}u+(first-1)*{s}u+j; out[1]={s}; out[2]=0;",
                  "    return (w[7*(first-1)+j/2] >> (8*(j&1))) & 255u;"]
        else:
            raise UnsupportedLeaf("unknown stride layout")
        return "\n".join(c+["}", ""])


def recognize(calls, leaf, code):
    """Exact branch offsets certify the back edges and early exits."""
    seq = [row[1:] for row in code]
    setup = frame_setup(calls.image, leaf)
    step_call = [i for i, op in enumerate(seq) if op[:2] == ("JSL", "absl")]
    if not step_call or not step_call[0]:
        return
    i = step_call[0]
    load, mul = seq[i-1:i+1]
    step = load[2]
    if load[:2] != ("LDY", "immx") or not 1 <= step <= 255:
        return
    local = PROBE_D-2
    match_value = 0
    if setup == (8, 16, False) and len(seq) in (17, 18):
        counter = ("LDA","dp",14)
        save = ("STA","dp",14)
        test = seq[-3] if seq[-2][0] == "BCC" else seq[-4]
        count = test[2]
        if test[:2] != ("CMP","immm") or not 1 <= count <= 96:
            return
        prefix = [("LDA","immm",0), save]
        increment = [counter, ("INC","imp",0), save, test]
        if seq == [*prefix, ("BRA","rel8",23), ("ASL","imp",0), ("TAX","imp",0),
                   counter, load, mul, ("CLC","imp",0), ("ADC","immm",seq[9][2]),
                   ("STA","absx",seq[10][2]), *increment, ("BCC","rel8",-28), ("PLD","imp",0)]:
            kind, base = "fill", seq[9][2]
            slots = [seq[10][2]+2*j for j in range(count)]
            if base < 0x8000 or base+step*(count-1) > 65535:
                return
        else:
            compare = [("CMP","immm",65535)] if len(seq) == 18 else []
            extra = 3*len(compare)
            base = seq[6][2]
            if seq != [*prefix, ("BRA","rel8",22+extra), load, mul, ("TAX","imp",0),
                       ("LDA","absx",base), *compare, ("BNE","rel8",4), counter,
                       ("BRA","rel8",13), *increment, ("BNE","rel8",-27-extra),
                       ("LDA","immm",65535), ("PLD","imp",0)]:
                return
            kind, match_value = "search", 65535 if compare else 0
            slots = [base+j*step for j in range(count)]
    elif setup == (10, 16, True):
        advance = [load, mul, ("CLC","imp",0), ("ADC","immm",0x89d4)]
        if step != 45 or seq != [
                ("CMP","immm",65535), ("BNE","rel8",5), ("LDA","immm",0), ("BRA","rel8",46),
                ("LDX","immx",1), ("STX","dp",14), *advance, ("BRA","rel8",16), *advance,
                ("LDX","dp",14), ("INX","imp",0), ("STX","dp",14), ("TAX","imp",0),
                ("LDA","absx",2), ("CMP","immm",65535), ("BNE","rel8",-25),
                ("LDX","dp",14), ("TXA","imp",0), ("PLD","imp",0)]:
            return
        kind, count, base = "count", 8, 0x89d6
        slots = [base+step*j for j in range(count)]
    elif setup == (10, 14, True):
        if seq != [("TXY","imp",0), ("TAX","imp",0), ("TYA","imp",0), ("DEC","imp",0),
                   ("STA","dp",2), ("TXA","imp",0), ("DEC","imp",0), load, mul, ("CLC","imp",0),
                   ("ADC","immm",0x99f1), ("CLC","imp",0), ("ADC","dp",2), ("TAX","imp",0),
                   ("LDA","absx",0), ("AND","immm",255), ("PLD","imp",0)]:
            return
        kind, count, base, local = "lookup", 6, 0x99f1, PROBE_D-12
        slots = [base+step*j+offset for j in range(count) for offset in range(0,14,2)]
    elif setup == (2, 0, True) and len(seq) == 10:
        a, b, dst = (seq[j][2] for j in (5,7,8))
        if seq != [("DEC","imp",0), load, mul, ("TAX","imp",0), ("SEP","imm8",32),
                   ("LDA","absx",a), ("CLC","imp",0), ("ADC","absx",b),
                   ("STA","absx",dst), ("RTL","imp",0)]:
            return
        kind, count, base, local = "add", 6, dst, None
        slots = [v+step*j for j in range(count) for v in (a,b,dst)]
    else:
        return
    if (not all(0x2000 <= v < 65535 for v in slots)
            or len({b for v in slots for b in (v,v+1)}) != 2*len(slots)):
        raise UnsupportedLeaf("overlapping or wrapping stride slots")
    product(calls, mul[2])
    if local is not None:
        slots.append(local)
    return Stride(kind, step, count, base, tuple(slots), match_value)
