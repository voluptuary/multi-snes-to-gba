"""Isolated contracts for bounded record selection and linked-record cleanup."""
from dataclasses import dataclass, replace

from tools.port.native_leaf import UnsupportedLeaf, frame_setup, scalar_code
from tools.port.routine_probe import PROBE_D


@dataclass(frozen=True)
class Layout:
    packed: bool
    kind: str
    guarded: bool
    base: int
    slots: tuple
    forwarded: bool = False

    @property
    def table(self):
        return 0 if self.kind == "chain" else 2 if self.kind == "pointer" else 1

    @property
    def records(self):
        return self.table + (4 if self.packed else 8)

    @property
    def nodes(self):
        return self.records + 8*5

    def sample(self, n, a, inputs):
        # Cross all 8 selectors with all 8 mapped records and all NVZC inputs.
        # Additional cases take the sentinel exit without reading the mapping.
        selector, record = (n >> 4) & 7, (n >> 7) & 7
        words = list(inputs)
        if self.packed:
            pos, shift = self.table+selector//2, (selector & 1)*8
            words[pos] = (words[pos] & ~(255 << shift)) | (record << shift)
        else:
            words[self.table+selector] = record
        if self.kind == "chain":
            value = 65535 if n >= 1024 else selector
            if self.forwarded:
                words[-1] = value
            else:
                a = value
            length = (n + n//16) % 9
            path = [(record + i*3) % 8 for i in range(length)]
            words[self.records+5*record] = path[0] if path else 65535
            for node, successor in zip(path, path[1:]+[65535]):
                words[self.nodes+2*node+1] = successor
        else:
            words[0] = 65535 if n >= 1024 else selector
            if self.kind == "pointer":
                words[1] = 65535 if n >= 1024 else n
        return a, tuple(words)

    def invalid(self):
        words = [0]*len(self.slots)
        if self.kind == "chain":
            if self.forwarded:
                words[-1] = 8
                yield 0, tuple(words)
                words[-1] = 0
            else:
                yield 8, tuple(words)
            yield 0, tuple(words)  # node zero points to itself
            words[self.nodes+1] = 1
            yield 0, tuple(words)  # two-node cycle
            words[self.nodes+3] = 8
            yield 0, tuple(words)  # invalid late successor
        else:
            words[0] = 8
            yield 0, tuple(words)
            words[0] = 0
        for invalid in (8, 128, 65535):
            words[self.table] = invalid
            yield 0, tuple(words)

    def emit(self, signature):
        # All accesses are to the caller's compact word frame. Numeric address
        # results are observable source registers, never pointers to a bus.
        lines = [signature, "{", "    uint16_t *w = out+3;"]
        if self.kind == "chain":
            selector = f"w[{len(self.slots)-1}]" if self.forwarded else "first"
            lines += [f"    (void)first; uint16_t id = {selector};",
                      "    if (id == 65535u) { out[0]=second; out[1]=third; out[2]=1; return id; }"]
        else:
            lines += ["    (void)first; (void)second; (void)third;", "    uint16_t id = w[0];"]
            if self.guarded:
                pointer = self.kind == "pointer"
                lines += [f"    if (w[{int(pointer)}] == 65535u) {{",
                          "        out[0]=second; out[1]=third;",
                          f"        out[2]=(out[2]&64u)|{129 if pointer else 3}u;",
                          f"        return {self.base-82 if pointer else 0}u;", "    }"]
        lines.append("    if (id >= 8u) return 65535u;")
        if self.packed:
            lines.append(f"    uint16_t r = (w[{self.table}+id/2] >> (8*(id&1))) & 255u;")
        else:
            lines.append(f"    uint16_t r = w[{self.table}+id];")
        lines += ["    if (r >= 8u) return 65535u;", "    uint16_t offset = r*82u;"]
        if self.kind == "chain":
            lines += [f"    uint16_t *fields = w+{self.records}+5*r;",
                      f"    uint16_t *nodes = w+{self.nodes};",
                      "    uint16_t visited=0, node=fields[0];",
                      f"    uint16_t x=id*{1 if self.packed else 2}u;",
                      "    while (node != 65535u) {",
                      "        if (node >= 8u || (visited & (1u << node))) return 65535u;",
                      "        visited |= 1u << node;",
                      f"        x = {self.base}u+45u*node;",
                      "        node = nodes[2*node+1];", "    }",
                      "    for (unsigned i=0; i<8; ++i)",
                      "        if (visited & (1u << i)) nodes[2*i]=0;",
                      "    if (visited) {",
                      "        fields[0]=fields[1]=fields[2]=65535u;",
                      "        fields[3]=fields[4]=1;", "    }",
                      f"    out[0]=x; out[1]=w[{self.nodes+16}]=offset+34384u;",
                      "    out[2]=1; return visited ? 1u : 65535u;"]
        elif self.kind == "pointer":
            lines += [f"    out[0]=id*{1 if self.packed else 2}u; out[1]=82; out[2]=128;",
                      f"    return {self.base}u+offset;"]
        else:
            lines += [f"    uint16_t value=w[{self.records}+r];",
                      "    out[0]=offset; out[1]=82;",
                      "    out[2]=(out[2]&64u)|((value>>8)&128u)|(value ? 0u : 2u);",
                      "    return value;"]
        return "\n".join(lines+["}", ""])


def product(calls, target):
    # Only the low-byte multiply path is reachable for indices 0..7.
    leaf, _, cells = calls.resolve(target)
    code = scalar_code(calls.image, leaf)
    if (len(code) != 31 or leaf.ret != "RTL" or leaf.entry_m != (16,) or not leaf.bare or cells or leaf.dp_args
            or [i[1:] for i in code[:3]] != [("REP","imm8",16), ("XBA","imp",0), ("BEQ","rel8",38)]
            or code[-8][0] != code[2][0]+40
            or [i[1:] for i in code[-8:]] != [
                ("SEP","imm8",32), ("TYA","imp",0), ("REP","imm8",32), ("STA","absl",0x4202),
                ("NOP","imp",0), ("NOP","imp",0), ("LDA","absl",0x4216), ("RTL","imp",0)]):
        raise UnsupportedLeaf("unproven bounded product")


def recognize(calls, leaf, code):
    """Match all edges, operands and helper ABIs, not entry addresses."""
    seq = [ins[1:] for ins in code]
    # A frameless load-and-forward wrapper inherits the child's bounded layout.
    # Require a framed child, so even a recursive wrapper cannot be followed.
    if (len(seq) == 3 and not leaf.bare and leaf.frameless and leaf.ret == "RTS"
            and seq[0][:2] == ("LDA","abs") and seq[1][:2] == ("JSL","absl")):
        source = seq[0][2]
        child = calls.scan(seq[1][2])
        if (child.frameless or child.entry_m != (16,) or child.end-child.start != 107
                or not 0x2000 <= source < 65535):
            return
        layout = recognize(calls, child, scalar_code(calls.image, child))
        if layout and layout.kind == "chain" and all(abs(source-v) > 1 for v in layout.slots):
            return replace(layout, forwarded=True, slots=layout.slots+(source,))
        return
    chain = not leaf.frameless
    guarded = len(seq) >= 12 and seq[1:3] == [("CMP","immm",65535), ("BNE","rel8",5)]
    if chain:
        if (leaf.ret != "RTL" or frame_setup(calls.image, leaf) != (10, 16, True)
                or seq[:2] != [("CMP","immm",65535), ("BEQ","rel8",90)]):
            return
        seq = seq[2:]
    else:
        if leaf.bare or leaf.ret != "RTS":
            return
        if guarded:
            prefix, seq = seq[:5], seq[5:]
        if not seq or seq[0] != ("LDA","abs",0x8958):
            return
        seq = seq[1:]
    if len(seq) < 7:
        return
    packed = seq[0][:2] == ("JSL","absl")
    if packed:
        if seq[1] != ("NOP","imp",0):
            return
        helper = calls.scan(seq[0][2])
        if (helper.entry_m != (16,) or not helper.bare or helper.ret != "RTL"
                or [i[1:] for i in scalar_code(calls.image, helper)] != [
                    ("TAX","imp",0), ("LDA","absx",0x88e4), ("AND","immm",255),
                    ("BIT","immm",128), ("BEQ","rel8",3), ("ORA","immm",65280), ("RTL","imp",0)]):
            return
        seq = seq[2:]
    elif seq[:3] == [("ASL","imp",0), ("TAX","imp",0), ("LDA","absx",0x88e4)]:
        seq = seq[3:]
    else:
        return
    mul = seq[1]
    if seq[0] != ("LDY","immx",82) or mul[:2] != ("JSL","absl"):
        return
    product(calls, mul[2])
    tail = seq[2:]
    slots = list(range(0x88e4, 0x88e4+(8 if packed else 16), 2))
    if chain:
        advance = [("LDY","immx",45), mul, ("CLC","imp",0), ("ADC","immm",0x89d4), ("TAX","imp",0)]
        if tail != [
                ("CLC","imp",0), ("ADC","immm",0x8650), ("TAY","imp",0), ("STY","dp",14),
                ("LDA","absy",43), ("CMP","immm",65535), ("BEQ","rel8",63), *advance,
                ("LDA","immm",0), ("STA","absx",0), ("LDA","absx",2), ("CMP","immm",65535),
                ("BEQ","rel8",14), *advance, ("BRA","rel8",-28), ("LDA","immm",65535),
                ("LDY","dp",14), ("STA","absy",47), ("STA","absy",45), ("STA","absy",43),
                ("LDA","immm",1), ("STA","absy",49), ("STA","absy",51), ("PLD","imp",0)]:
            return
        kind, base = "chain", 0x89d4
        slots.extend(0x8650+82*i+j for i in range(8) for j in (43,45,47,49,51))
        slots.extend(base+45*i+j for i in range(8) for j in (0,2))
        slots.append(PROBE_D-2)
    elif len(tail) == 3 and tail[-1] == ("RTS","imp",0):
        base = tail[1][2]
        if tail[:2] == [("CLC","imp",0), ("ADC","immm",0x8650)] and guarded:
            kind = "pointer"
            slots.insert(0, 0x88e0)
        elif tail[:2] == [("TAX","imp",0), ("LDA","absx",base)] and 0x2000 <= base <= 0xfdbf:
            kind = "field"
            slots.extend(base+82*i for i in range(8))
        else:
            return
        slots.insert(0, 0x8958)
        if guarded and prefix != [
                ("LDA","abs",slots[1 if kind == "pointer" else 0]), ("CMP","immm",65535),
                ("BNE","rel8",5), ("LDA","immm",base-82 if kind == "pointer" else 0),
                ("BRA","rel8",19)]:
            return
    else:
        return
    if len({byte for pos in slots for byte in (pos,pos+1)}) != 2*len(slots):
        raise UnsupportedLeaf("record slot alias")
    return Layout(packed, kind, guarded, base, tuple(slots))
