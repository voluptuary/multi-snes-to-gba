from collections import defaultdict
from dataclasses import dataclass

from tools.port.native_calls import probe_leaf
from tools.port.native_leaf import UnsupportedLeaf, decode


@dataclass(frozen=True)
class Transfer:
    start: int
    end: int
    copy: bool
    m8: bool
    destination: int
    source: int | None

    @property
    def name(self):
        return f"transfer_{self.start:06x}"

    @property
    def signature(self):
        arg = "const volatile uint8_t *src" if self.copy else "uint16_t a"
        return f"uint32_t {self.name}(volatile uint8_t *dst, {arg}, uint16_t count)"

    def emit(self):
        initial = "    uint16_t a = count;\n" if self.copy else ""
        read = "        a = (uint16_t)((a & 0xff00u) | src[y]);\n" if self.copy else ""
        return (self.signature + "\n{\n" + initial +
                "    uint16_t y = count;\n"
                "    while (--y < 0x8000u) {\n" + read +
                "        dst[y] = (uint8_t)a;\n"
                "    }\n"
                "    return ((uint32_t)y << 16) | a;\n"
                "}\n")


def lower_transfer(image, start, m8):
    copy = not m8
    end = start + (15 if copy else 13)
    leaf = probe_leaf(start, end, "RTL", frameless=True, bare=True)
    code = [ins[1:] for ins in decode(image, leaf)]
    suffix = [("REP", "imm8", 0x30), ("RTL", "imp", 0)]
    if copy and len(code) == 9:
        src, dst = code[3][2], code[4][2]
        expected = [("TAY", "imp", 0), ("SEP", "imm8", 0x20), ("BRA", "rel8", 4),
                    ("LDA", "dpindly", src), ("STA", "dpindly", dst),
                    ("DEY", "imp", 0), ("BPL", "rel8", -7)]
    elif not copy and len(code) == 8:
        src, dst = None, code[4][2]
        expected = [("SEP", "imm8", 0x20), ("TXY", "imp", 0), ("DEY", "imp", 0),
                    ("BMI", "rel8", 4), ("STA", "dpindly", dst), ("BRA", "rel8", -7)]
    else:
        raise UnsupportedLeaf(f"${start:06X}: unsupported byte loop")
    if (code != expected + suffix or dst > 0xfd
            or (src is not None and (src > 0xfd or abs(src-dst) < 3))):
        raise UnsupportedLeaf(f"${start:06X}: unsupported transfer or pointer layout")
    return Transfer(start, end, copy, m8, dst, src)


def discover_transfers(image, graph):
    contracts = defaultdict(set)
    for ins in graph.insns.values():
        if ins.mnem in ("JSR", "JSL") and ins.target is not None:
            contracts[ins.target].add((ins.mnem, ins.operand, ins.m, ins.x))
    transfers = {}
    for pc, sites in sorted(contracts.items()):
        if len(sites) != 1 or pc not in graph.insns:
            continue
        op, target, m8, x8 = next(iter(sites))
        if (op != "JSL" or target != 0xc00000+pc or x8
                or graph.insns[pc].mnem != ("SEP" if m8 else "TAY")):
            continue
        try:
            transfer = lower_transfer(image, target, m8)
        except UnsupportedLeaf:
            continue
        transfers[target] = transfer
    return transfers


def save_bindings(transfers):
    expected = (Transfer(0xc08eed, 0xc08efc, True, False, 14, 18),
                Transfer(0xc08f15, 0xc08f22, False, True, 14, None))
    for row in expected:
        if transfers.get(row.start) != row:
            raise UnsupportedLeaf(f"${row.start:06X}: missing or changed save transfer ABI")
    return ("".join(transfers[row.start].emit() for row in expected) +
            f"#define eb_save_copy_bytes {expected[0].name}\n"
            f"#define eb_save_fill_bytes {expected[1].name}\n")


def save_mirror(image):
    start = 0xa11c
    sequence = bytes.fromhex("e2 20 a9 30 8f f0 7f 30 1a 8f f0 7f 31 cf f0 7f 30 f0 0c")
    if image[0xffd8] != 3 or image[start:start+len(sequence)] != sequence:
        raise UnsupportedLeaf("$C0:A11C: unsupported save mirror layout")
    offset = int.from_bytes(image[start+5:start+7], "little") - 0x6000
    value = image[start+3]
    return ("static inline void eb_save_mirror(volatile uint8_t *save)\n{\n"
            f"    save[{offset}] = {value};\n"
            f"    save[{offset}] = {value+1};\n"
            "}\n")
