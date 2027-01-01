"""Lower bounded HiROM routines with M16/X16 interfaces to C at build time.

The probe ABI exposes register and scalar memory results for comparison.
Cartridge bindings expose only the gameplay inputs, outputs and private words.
"""
from dataclasses import dataclass, field

from tools.disasm.opcodes import BRANCHES, OPCODES, operand_size


class UnsupportedLeaf(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class CallBinding:
    """Explicit side-effect-only callee; consumes initialized words by value."""
    arguments: tuple[str, ...]
    statement: str


@dataclass(frozen=True, slots=True)
class Leaf:
    start: int
    end: int  # exclusive, including the return
    signature: str
    inputs: dict[str, str]
    reads: dict[int, str]
    writes: dict[int, str]
    byte_arrays: dict[int, tuple[str, int]]
    ret: str
    probe: bool = False
    calls: dict[int, CallBinding] = field(default_factory=dict)
    returns_a: bool = True
    frameless: bool = False
    bare: bool = False  # No REP #$31: inherit C as well as N/V/Z.
    callees: dict[int, "Leaf"] = field(default_factory=dict)
    frame_bytes: int = 0  # Maximum simultaneous private DP allocation.
    exits: tuple[int, ...] = ()  # Reachable return opcodes, not call continuations.
    word_views: frozenset[int] = frozenset()  # Unaligned views of adjacent scalar words.
    dp_args: tuple[int, ...] = ()  # Read-only words relative to *incoming* D, after scalar slots.
    entry_m: tuple[int, ...] = (16,)  # Observed callers; REP normalizes A before any use.

    def addresses(self, slots, direct_page):
        if any(direct_page+offset+2 > 0x2000 for offset in self.dp_args):
            raise UnsupportedLeaf(f"${self.start:06X}: DP argument escapes WRAM mirror")
        for address in slots:
            if address < 0x2000 and address+2 > direct_page-self.frame_bytes:
                raise UnsupportedLeaf(f"${self.start:06X}: scalar ${address:04X} overlaps "
                                      f"DP arena at D=${direct_page:04X}, depth={self.frame_bytes}")
        return slots + tuple(direct_page+offset for offset in self.dp_args)


def frame_setup(image: bytes, leaf: Leaf) -> tuple[int, int, bool]:
    """Recognize REP #$31; PHD; [PHA;] TDC; ADC #-size; TCD; [PLA]."""
    pc, end = leaf.start, leaf.end
    if not 0xc00000 <= pc < end <= 0x1000000 or pc >> 16 != (end-1) >> 16:
        raise UnsupportedLeaf(f"${pc:06X}: invalid HiROM extent")
    body = image[pc-0xc00000:end-0xc00000]
    if leaf.bare:
        if not leaf.frameless or len(body) != end-pc:
            raise UnsupportedLeaf(f"${pc:06X}: invalid bare entry")
        return 0, 0, True
    if leaf.frameless:
        # REP #$31 leaves N/V/Z alone and clears C. No private DP words.
        if len(body) != end-pc or len(body) < 3 or body[:2] != b"\xc2\x31":
            raise UnsupportedLeaf(f"${pc:06X}: unknown frameless entry")
        return 2, 0, True
    if len(body) != end-pc or len(body) < 10 or body[:3] != b"\xc2\x31\x0b":
        raise UnsupportedLeaf(f"${pc:06X}: unknown frame setup")
    saved = body[3] == 0x48
    pos = 4 if saved else 3
    size = 256-body[pos+2]
    if (body[pos:pos+2] != b"\x7b\x69" or body[pos+3:pos+5] != b"\xff\x5b"
            or (saved and body[pos+5] != 0x68) or not 2 <= size <= 0x80):
        raise UnsupportedLeaf(f"${pc:06X}: unknown frame setup")
    return pos+5+int(saved), size, saved


def incoming_width(image, pc, m8, x8):
    offset = pc-0xc00000
    if m8 and not x8 and offset >= 0 and image[offset:offset+2] in (b"\xc2\x20", b"\xe2\x20"):
        return False, False
    return m8, x8


def index_width_gate(image, pc):
    """CPX #word; BCC; both successors set M before reading A or memory."""
    pos = pc-0xc00000
    if (pos < 0 or pos+7 > len(image) or image[pos] != 0xe0 or image[pos+3] != 0x90):
        return False
    target = pos+5+int.from_bytes(image[pos+4:pos+5], "little", signed=True)
    return (0 <= target < len(image)-1 and
            all(image[p:p+2] in (b"\xc2\x20", b"\xe2\x20") for p in (pos+5,target)))


def decode(image: bytes, leaf: Leaf, *, index_gates=False, owned=None) -> list[tuple[int, str, str, int]]:
    offset, _, _ = frame_setup(image, leaf)
    begin, end = leaf.start+offset, leaf.end
    pending = [(begin, False, False)]
    states = {}
    decoded = {}
    covered = set()
    while pending:
        pc, m8, x8 = pending.pop()
        if not begin <= pc < end:
            raise UnsupportedLeaf(f"${pc:06X}: escaping edge")
        while begin <= pc < end:
            if index_gates and m8 and not x8 and index_width_gate(image, pc):
                m8 = False
            state = incoming_width(image, pc, m8, x8)
            if pc in states:
                if states[pc] != state:
                    raise UnsupportedLeaf(f"${pc:06X}: inconsistent width at decode join")
                break
            states[pc] = state
            op, mode = OPCODES[image[pc-0xc00000]]
            size = 1 + operand_size(mode, m8, x8)
            if pc+size > end:
                raise UnsupportedLeaf(f"${pc:06X}: truncated {op}")
            span = range(pc, pc+size)
            if not covered.isdisjoint(span):
                raise UnsupportedLeaf(f"${pc:06X}: branch into operand")
            covered.update(span)
            value = int.from_bytes(image[pc-0xc00000+1:pc-0xc00000+size],
                                   "little", signed=mode == "rel8")
            decoded[pc] = (pc, op, mode, value)
            if op in ("REP", "SEP"):
                if value & 0x20:
                    m8 = op == "SEP"
                if value & 0x10:
                    x8 = op == "SEP"
            elif leaf.probe and op in ("JSR", "JSL") and not x8:
                m8 = False
            elif op == "PLP":
                m8 = x8 = False
            if op in BRANCHES | {"BRA"} and mode == "rel8":
                pending.append((pc+2+value, m8, x8))
                if op == "BRA":
                    break
            elif (op, mode) == ("JMP", "abs"):
                pending.append(((pc & 0xff0000) | value, m8, x8))
                break
            elif op in ("RTS", "RTL", "RTI"):
                break
            pc += size
    if owned is not None:
        if covered != owned-set(range(leaf.start,begin)):
            raise UnsupportedLeaf(f"${begin:06X}: disjoint ownership mismatch")
    elif len(covered) != end-begin:
        raise UnsupportedLeaf(f"${begin:06X}: unreachable bytes in routine")
    result = [decoded[pc] for pc in sorted(decoded)]
    suffix = [leaf.ret] if leaf.frameless else ["PLD", leaf.ret]
    if owned is not None and leaf.frameless:
        if tuple(pc for pc, op, _, _ in result if op == leaf.ret) != leaf.exits or not leaf.exits:
            raise UnsupportedLeaf("sparse return mismatch")
        return result
    if leaf.ret not in ("RTL", "RTS") or [i[1] for i in result[-len(suffix):]] != suffix:
        raise UnsupportedLeaf(f"${pc:06X}: wrong return ABI")
    return result if leaf.frameless else result[:-1]


def word_fill(code):
    if len(code) != 11 or code[-1][1] not in ("RTS", "RTL"):
        return None
    y, word, base, count = (code[i][3] for i in (0, 3, 4, 8))
    if [ins[1:] for ins in code[:-1]] != [
            ("LDY", "immx", y), ("LDX", "immx", 0), ("BRA", "rel8", 9),
            ("LDA", "immm", word), ("STA", "absy", base),
            ("INY", "imp", 0), ("INY", "imp", 0), ("INX", "imp", 0),
            ("CPX", "immx", count), ("BCC", "rel8", -14)]:
        return None
    start = y+base
    if not (1 <= count <= 64 and 0x2000 <= start and start+2*count <= 0x10000):
        return None
    return range(start, start+2*count, 2)


def indexed_word_fills(code):
    if len(code) < 11 or code[-1][1] not in ("RTL", "RTS"):
        return None
    count = code[-3][3]
    if not 1 <= count <= 64 or [row[1:] for row in code[-4:-1]] != [
            ("INY", "imp", 0), ("CPY", "immx", count),
            ("BCC", "rel8", code[2][0]-code[-1][0])]:
        return None
    if [row[1:] for row in code[:5]] != [
            ("LDY", "immx", 0), ("BRA", "rel8", code[-3][0]-code[2][0]),
            ("TYA", "imp", 0), ("ASL", "imp", 0), ("TAX", "imp", 0)]:
        return None
    result = [(code[0][0], "LDY", "immx", count),
              (code[4][0], "LDX", "immx", 2*(count-1))]
    used = set()
    loaded = False
    for pc, op, mode, value in code[5:-4]:
        if (op, mode) == ("LDA", "immm"):
            result.append((pc, op, mode, value))
            loaded = True
            continue
        if mode != "absx" or not (op == "STZ" or (op == "STA" and loaded)):
            return None
        span = range(value, value+2*count, 2)
        if value < 0x2000 or span.stop > 0x10000 or not used.isdisjoint(range(value, span.stop)):
            return None
        used.update(range(value, span.stop))
        result.append((pc, "CLEAR" if op == "STZ" else "FILL", "words", span))
    if loaded and 0 < len(used) <= 256:
        return result+[code[-3], code[-1]]
    return None


def descending_word_stores(code):
    if not any(op == "BPL" for _, op, _, _ in code):
        return code
    if any(op in (BRANCHES - {"BPL"}) | {"BRA", "JMP", "SEP", "PLP"}
           for _, op, _, _ in code):
        return code
    result = []
    start = 0
    for i, (pc, op, mode, offset) in enumerate(code):
        if op != "BPL":
            continue
        if i-start < 4 or mode != "rel8" or any(row[1:3] != ("DEX", "imp") for row in code[i-2:i]):
            return code
        entry = next((j for j in range(start+1, i-2) if code[j][0] == pc+2+offset), None)
        if entry is None:
            return code
        init = entry-1
        if code[init][1:3] == ("LDA", "immm"):
            init -= 1
        if init < start or code[init][1:3] != ("LDX", "immx"):
            return code
        limit = code[init][3]
        if limit & 1 or limit > 254:
            return code
        result.extend(code[start:entry])
        body = code[entry:i-2]
        indexed = [row[1:] for row in body[:2]] == [("TXA", "imp", 0), ("ADC", "immm", 2)]
        if indexed:
            body = body[2:]
        if not body or (indexed and len(body) != 1):
            return code
        used = set()
        for loc, store, form, base in body:
            if form != "absx" or store not in ("STA", "STZ") or (indexed and store != "STA"):
                return code
            span = range(base, base+limit+2, 2)
            if base < 8 or span.stop > 0x10000 or not used.isdisjoint(range(base, span.stop)):
                return code
            used.update(range(base, span.stop))
            action = "INDEX_WORDS" if indexed else "CLEAR" if store == "STZ" else "FILL"
            result.append((loc, action, "words", span))
        result.append((pc, "LDX", "immx", 0xfffe))
        start = i+1
    return result+code[start:]


def scalar_code(image, leaf):
    """Specialize probe accesses only on paths with a unique constant index."""
    code = decode(image, leaf)
    if not leaf.probe or not code:
        return code
    code = descending_word_stores(code)
    fills = indexed_word_fills(code)
    if fills:
        return fills
    if len(code) == 7 and code[0][1:3] == ("STZ", "abs"):
        start, count = code[0][3], code[3][3]+1
        if (0x2000 <= start and count <= 128 and start+count+1 <= 0x10000
                and [row[1:] for row in code[1:5]] == [
                    ("LDX", "immx", start), ("LDY", "immx", start+1),
                    ("LDA", "immm", count-1), ("MVN", "blk", 0x7e7e)]
                and code[5][1:3] == ("LDA", "immm") and code[6][1] == leaf.ret):
            return [(code[1][0], "LDX", "immx", start+count),
                    (code[2][0], "LDY", "immx", (start+count+1) & 65535),
                    (code[4][0], "CLEAR", "words", range(start, start+count+1, 2)),
                    code[5], code[6]]
    span = word_fill(code)
    if span:
        count = len(span)
        return [(code[0][0], "LDY", "immx", (code[0][3]+2*count) & 65535),
                (code[1][0], "LDX", "immx", count), code[3],
                (code[4][0], "FILL", "words", span), code[8], code[10]]
    if not any(mode in ("absx", "absl") for _, _, mode, _ in code):
        return code
    edges = {}
    for pc, op, mode, v in code:
        if op in BRANCHES or op == "BRA":
            edges[pc] = pc+2+v
        elif (op, mode) == ("JMP", "abs"):
            edges[pc] = (pc & 0xff0000) | v
    joins = set(edges.values())
    for i, (pc, op, mode, value) in enumerate(code):
        if not i or pc in joins:
            continue
        _, prev, form, index = code[i-1]
        if (op, mode, prev, form) == ("JSL", "absl", "LDA", "immm"):
            # TAX / LDA base,X / AND #$ff / BIT #$80 / BEQ RTL /
            # ORA #$ff00 / RTL. Only inline this complete, bank-local
            # pattern. The generic target still has an unconstrained A.
            offset = value-0xc00000
            body = image[offset:offset+16]
            if (offset >= 0 and value & 65535 <= 0xfff0 and
                    body[:2] == b"\xaa\xbd" and
                    body[4:] == bytes.fromhex("29 ff 00 89 80 00 f0 03 09 00 ff 6b")):
                address = int.from_bytes(body[2:4], "little")+index
                if 0x2000 <= address <= 0xfffe:
                    code[i] = pc, "SIGNED_BYTE_CALL", "abs", address
    if any(op in ("SEP", "PLP") for _, op, _, _ in code):
        return code
    if any(dest <= pc for pc, dest in edges.items()):
        return code
    incoming = {code[0][0]: {None}}
    for i, (pc, op, mode, value) in enumerate(code):
        indices = incoming.get(pc, {None})
        if mode == "absx" and op in ("LDA", "STA") and None not in indices and len(indices) == 1:
            address = value + next(iter(indices))
            if 0x100 <= address <= 0xfffe:
                code[i] = pc, op, "abs", address
        if (op, mode) == ("LDX", "immx"):
            indices = {value}
        elif op not in BRANCHES | {"BRA", "JMP", "LDA", "STA", "CMP", "CPY", "AND", "ORA", "NOP"}:
            indices = {None}
        if pc in edges:
            incoming.setdefault(edges[pc], set()).update(indices)
        if op not in ("BRA", "JMP", "RTS", "RTL") and i+1 < len(code):
            incoming.setdefault(code[i+1][0], set()).update(indices)
    return code


def counted_loops(code):
    """Prove a single-entry LDY #n; ...; DEY; BNE loop, no other Y writes.

    Forward branches inside may skip arithmetic but never the decrement.
    A back edge must not import the first iteration's tighter value bounds.
    """
    starts = {row[0]: i for i, row in enumerate(code)}
    loops = {}
    for i, (pc, op, mode, value) in enumerate(code):
        if op != "BNE" or mode != "rel8" or value >= -2 or code[i-1][1] != "DEY":
            continue
        top = pc+2+value
        j = starts.get(top)
        if not j or code[j-1][1:3] != ("LDY", "immx") or not 1 <= code[j-1][3] <= 64:
            continue
        for k, (src, name, form, arg) in enumerate(code[:i]):
            if form == "rel8" or (name == "JMP" and form == "abs"):
                dest = src+2+arg if form == "rel8" else (src & 0xff0000) | arg
                if (k < j and top <= dest <= pc) or (k >= j and not src < dest < pc):
                    break
            if j <= k < i-1 and name in {
                    "LDY", "TAY", "TXY", "INY", "DEY", "PLY", "JSL", "JSR", "REP", "SEP",
                    "PHP", "PLP", "PHA", "PLA", "PHX", "PLX", "PHY"}:
                break
        else:
            loops[top] = pc
    return loops


def lower(image: bytes, leaf: Leaf, *, probe_dp=None, probe_exit_m8=False) -> str:
    """Intersect initialized locals at joins, including proven counted loops."""
    code = scalar_code(image, leaf)
    if probe_dp is not None or probe_exit_m8:
        if not leaf.probe or not leaf.frameless or leaf.dp_args or leaf.entry_m != (16,):
            raise UnsupportedLeaf("fixed DP composition requires a frameless M16 probe")
        if probe_dp is not None:
            # Only the isolated ABI equates D-relative cells with DBR=$7E slots.
            if not 0x100 <= probe_dp <= 0x1e00:
                raise UnsupportedLeaf("invalid fixed probe D")
            code = [(pc, op, "abs", probe_dp+v) if mode == "dp" else (pc, op, mode, v)
                    for pc, op, mode, v in code]
    _, frame_size, saved = frame_setup(image, leaf)
    inputs = leaf.inputs.copy()
    reads, writes = leaf.reads.copy(), leaf.writes.copy()
    for addr in leaf.word_views:
        # Little endian; form a view without a misaligned ARM load or an
        # aliased C pointer. Snapshot before changing either backing word.
        lo, hi = reads[addr-1], reads[addr+1]
        reads[addr] = f"(({lo} >> 8) | (({hi} & 255u) << 8))"
        writes[addr] = ("{{ uint16_t view = {value}; "
                        f"{lo} = ({lo} & 255u) | (view << 8); "
                        f"{hi} = ({hi} & 0xff00u) | (view >> 8); "
                        "}}")
    # Probe input out[0] holds caller D before it becomes the X result.
    # For $0100 <= D < $1FF0, binary ADC of -size sets C and clears V.
    # PLA restores A and sets word N/Z; otherwise TCD sets N/Z.
    if not saved:
        if not leaf.probe:
            raise UnsupportedLeaf(f"${leaf.start:06X}: unbound direct page")
        unused_input = inputs["a"]
        inputs["a"] = f"out[0] - {frame_size}"
    if leaf.frameless:
        inputs["carry"] = "out[2] & 1" if leaf.bare else "0"
        if leaf.probe:
            inputs.update(overflow="(out[2] >> 6) & 1", negative="(out[2] >> 7) & 1",
                          zero="(out[2] >> 1) & 1")
    elif leaf.probe:
        inputs.update(carry="1", overflow="0", negative="a >> 15", zero="a == 0")
    targets = set()
    incoming = {code[0][0]: {name: int(expr) if expr.isdecimal() else 65535
                             for name, expr in inputs.items()}}
    emitted = []
    locals_used = set(inputs)
    consumed = set()
    tables = {}
    loops = counted_loops(code)
    m8 = x8 = False
    stack = ()
    shapes = {code[0][0]: (m8, x8, stack)}
    multiply = None
    local_spans = {}
    for index, (pc, op, mode, value) in enumerate(code):
        def reject(reason):
            raise UnsupportedLeaf(f"${pc:06X}: {op} {mode}: {reason}")

        if pc not in incoming:
            reject("unreachable or misaligned entry")
        m8, x8, stack = shapes[pc]
        defined = incoming[pc].copy()
        if pc in loops:
            defined = {key: 65535 for key in defined}
        if x8 and (not m8 or op not in ("REP", "PLP", "LDA", "STA", "STZ", "TYA", "TXA",
                                        "LDX", "LDY", "STX", "STY", "AND", "ORA", "EOR", "INC", "DEC")):
            reject("unsupported X8 operation")
        if m8 and not x8 and not (probe_exit_m8 and op == leaf.ret) and not (
                leaf.probe and op in BRANCHES | {"JSR", "JSL", "BRA"}) and op not in (
                             "REP", "XBA", "LDA", "STA", "STZ", "STX", "STY", "TYA", "TXA", "PHA", "PLA",
                             "PLP", "AND", "ORA", "EOR"):
            reject("unsupported M8 operation")
        lines = []

        def read(name):
            if name not in defined:
                reject(f"unbound {name}")
            consumed.add(name)
            return name

        def bound(expr):
            return int(expr) if expr.isdecimal() else defined.get(expr, 65535)

        def assign(name, expr, maximum=None):
            locals_used.add(name)
            defined[name] = bound(expr) if maximum is None else maximum
            lines.append(f"{name} = {expr};")

        def edge(target, facts=None):
            shape = (*incoming_width(image, target, m8, x8), stack)
            if shapes.setdefault(target, shape) != shape:
                reject("inconsistent width or temporary stack")
            if loops.get(target) == pc:
                return
            if target <= pc or target >= leaf.end:
                reject("backward or escaping edge")
            path = defined if facts is None else facts
            other = incoming.get(target, path)
            incoming[target] = {k: max(path[k], other[k]) for k in path.keys() & other.keys()}

        def local(pos, width):
            # Only exact same-span reuse is valid. Packed private frames
            # can place a word at an odd offset after a single byte.
            if (pos+width > frame_size or (not leaf.probe and (width != 2 or pos & 1))
                    or any(local_spans.setdefault(p, (pos, width)) != (pos, width)
                           for p in range(pos, pos+width))):
                reject("overlapping or external DP word")
            return f"local_{pos}" if width == 2 else f"byte_{pos}"

        def dp():
            return local(value, 1 if m8 else 2)

        def operand():
            if mode in ("immm", "immx"):
                return str(value)
            if mode == "dp":
                relative = value-frame_size
                if relative >= 0 and (relative & ~1) in leaf.dp_args:
                    slot = 3+len(leaf.reads)+leaf.dp_args.index(relative & ~1)
                    if relative & 1:
                        if not m8:
                            reject("unaligned DP argument")
                        return f"(out[{slot}] >> 8)"
                    return f"out[{slot}]"
                if (op == "LDA" and not m8 and local_spans.get(value) == (value, 1)
                        and code[index+1][1:] == ("AND", "immm", 255)):
                    # No high-byte value or provisional N/Z can escape the
                    # immediate mask. Do not read an uninitialized neighbor.
                    return read(local(value, 1))
                return read(dp())
            if mode == "abs" and value in reads:
                return reads[value]
            if mode == "absx" and value in leaf.byte_arrays:
                # The next AND discards the high byte. Never overread
                # the final byte of an external native array.
                if op != "LDA" or code[index+1][1:] != ("AND", "immm", 255):
                    reject("word load exceeds byte binding")
                name, length = leaf.byte_arrays[value]
                if defined.get("x", 65535) >= length:
                    reject("unproven array index")
                return f"{name}[{read('x')}]"
            if mode == "abslx" and value in leaf.byte_arrays and leaf.probe:
                # A specialized native caller supplies the converted table
                # and must treat the reserved result as an ABI violation.
                if op != "LDA" or m8 or code[index+1][1:] != ("AND", "immm", 255):
                    reject("indexed ROM word escapes byte window")
                name, length = leaf.byte_arrays[value]
                lines.append(f"if ({read('x')} >= {length}u) return UINT16_MAX;")
                return f"{name}[x]"
            if mode == "abslx" and value in leaf.reads:
                if defined.get("x") != 0:
                    reject("unproven constant ROM index")
                return leaf.reads[value]
            if mode == "abslx" and leaf.probe:
                size = bound(read("x"))+2
                if value < 0xc00000 or value-0xc00000+size > len(image):
                    reject("indexed table escapes HiROM")
                for bank in {0xc00000, leaf.start & 0xff0000}:
                    if value < bank+0x8170 and value+size > bank+0x8141:
                        reject("table overlaps probe shim")
                tables[value] = max(size, tables.get(value, 0))
                name = f"rom_{value:06x}"
                return f"({name}[x] | ((uint16_t){name}[x+1] << 8))"
            reject("unbound read")

        def load(reg, expr, maximum=None):
            assign(reg, expr, maximum)
            assign("zero", f"{reg} == 0")
            assign("negative", f"{reg} >> 15")

        def flags():
            return (f"{read('carry')} | ({read('overflow')} << 6) | "
                    f"({read('negative')} << 7) | ({read('zero')} << 1)")

        def restore(expr):
            for name, bit in (("carry", 0), ("overflow", 6), ("negative", 7), ("zero", 1)):
                assign(name, f"({expr} >> {bit}) & 1", 1)

        def load_low(expr):
            # M8 retains the hidden B byte. Only the new low byte sets N/Z.
            assign("a", f"({read('a')} & 0xff00u) | (({expr}) & 255)")
            assign("zero", "(a & 255) == 0")
            assign("negative", "(a >> 7) & 1")

        # The long operand fetch contributes four CPU cycles before the
        # result data phase. Count only straight-line minimum cycle costs.
        # A jump into this interval could observe an older product.
        if multiply is not None and (op, mode, value) in (
                ("LDA", "absl", 0x004216), ("ADC", "absl", 0x004216)):
            costs = {("CLC", "imp"): 2, ("ADC", "immm"): 3, ("STA", "abs"): 5,
                     ("NOP", "imp"): 2, ("REP", "imm8"): 3, ("TYA", "imp"): 2,
                     ("XBA", "imp"): 3, ("AND", "immm"): 3, ("TAY", "imp"): 2,
                     ("LDY", "abs"): 5, ("LDA", "abs"): 4, ("SEP", "imm8"): 3}
            delay = code[multiply+1:index]
            if (pc in targets or any(p in targets or (n, f) not in costs for p, n, f, _ in delay)
                    or 4+sum(costs[n, f] for _, n, f, _ in delay) < 8):
                reject("unproven multiply latency")
            multiply = None
            mode = "product"

        match op, mode:
            case "INDEX_WORDS", "words":
                if defined.get("carry") != 0:
                    reject("unproven index carry")
                for address in reversed(value):
                    lines.append(writes[address].format(value=str(address-value.start+2)))
                assign("a", "2")
                assign("carry", "0")
                assign("overflow", "0")
            case "CLEAR", "words":
                for address in value:
                    result = "0" if address+1 < value.stop else f"{reads[address]} & 0xff00u"
                    lines.append(writes[address].format(value=result))
            case "FILL", "words":
                for address in value:
                    lines.append(writes[address].format(value=read("a")))
            case "SIGNED_BYTE_CALL", "abs":
                # M16/X16 (the width gates above reject short inputs).
                # BIT immediate sets only Z. On the negative path ORA
                # sets N and clears Z. C/V and Y survive both paths.
                assign("x", read("a"))
                assign("a", f"{operand()} & 255u")
                assign("negative", "a >> 7")
                assign("zero", "a < 128u")
                assign("a", "(a ^ 128u) - 128u")
            case "NOP", "imp":
                pass
            case "REP", "imm8" if value in (0x10, 0x20, 0x30) and not m8:
                pass  # Both widths are already 16.
            case "PHP", "imp" if leaf.probe and not index and leaf.bare:
                # Only save entry status. PLP must restore at M16/X16.
                stack += ("status",)
            case "PLP", "imp" if stack == ("status",):
                stack = ()
                m8 = x8 = False
                restore("out[2]")
            case "REP", "imm8" if value in (0x20, 0x30, 0x31):
                if x8 and value == 0x20:
                    reject("unsupported M16/X8 transition")
                m8 = x8 = False
                if value == 0x31:
                    assign("carry", "0", 0)
            case "SEP", "imm8" if value == 0x30 and leaf.probe:
                # X=1 immediately discards both high bytes; restoring P
                # widens the registers but does not recover those bytes.
                m8 = x8 = True
                for reg in ("x", "y"):
                    assign(reg, f"{read(reg)} & 255", 255)
            case "SEP", "imm8" if value == 0x20:
                m8 = True
            case "PHA", "imp" if m8:
                assign(f"temp_{len(stack)}", f"{read('a')} & 255")
                stack += ("byte",)
            case "PLA", "imp" if m8:
                if not stack or stack[-1] != "byte":
                    reject("unmatched byte pull")
                stack = stack[:-1]
                load_low(read(f"temp_{len(stack)}"))
            case ("TYA" | "TXA"), "imp" if m8:
                load_low(read(op[1].lower()))
            case ("PHA" | "PHX" | "PHY"), "imp":
                assign(f"temp_{len(stack)}", read(op[-1].lower()))
                stack += ("word",)
            case ("PLA" | "PLX" | "PLY"), "imp" if stack and stack[-1] == "word":
                stack = stack[:-1]
                load(op[-1].lower(), read(f"temp_{len(stack)}"))
            case "STA", "absl" if leaf.probe and (value, m8) in ((0x004202, False), (0x004203, True)):
                # Word store supplies both unsigned factors. A subsequent
                # byte write can reuse the low factor only if it dominates.
                if multiply is not None or pc in loops:
                    reject("overlapping multiplier use")
                multiply = index
                if not m8:
                    assign("factor", f"{read('a')} & 255", 255)
                other = f"{read('a')} & 255" if m8 else f"{read('a')} >> 8"
                assign("product", f"{read('factor')} * ({other})", 65025)
            case "LDA", "product" if not m8:
                load("a", read("product"))
            case "LDA", _ if m8:
                load_low(operand())
            case ("INC" | "DEC"), "imp" if m8:
                load_low(read("a")+(" + 1" if op == "INC" else " - 1"))
            case ("LDX" | "LDY"), _ if x8:
                reg = op[-1].lower()
                assign(reg, f"({operand()}) & 255", 255)
                assign("zero", f"{reg} == 0")
                assign("negative", f"{reg} >> 7")
            case ("STA" | "STZ"), "dp" if m8 and leaf.probe:
                assign(dp(), f"{read('a')} & 255" if op == "STA" else "0", 255)
            case ("STX" | "STY"), "dp" if not x8:
                assign(local(value, 2), read(op[-1].lower()))
            case ("STA" | "STZ" | "STX" | "STY"), _ if x8 or (m8 and op in ("STA", "STZ")):
                if mode != "abs" or value not in writes or value not in reads:
                    reject("unbound byte write")
                low = "0" if op == "STZ" else f"({read(op[-1].lower())} & 255)"
                expr = f"({reads[value]} & 0xff00u) | {low}"
                lines.append(writes[value].format(value=expr))
            case ("LDA" | "LDX" | "LDY"), _:
                load(op[-1].lower(), operand())
            case ("STA" | "STX" | "STY"), "dp":
                assign(dp(), read(op[-1].lower()))
            case ("STA" | "STX" | "STY"), "abs" if value in writes:
                lines.append(writes[value].format(value=read(op[-1].lower())))
            case "STZ", "abs" if value in writes:
                lines.append(writes[value].format(value="0"))
            case "STZ", "dp":
                assign(dp(), "0")
            case ("TXA" | "TAX" | "TAY" | "TYA" | "TXY" | "TYX"), "imp":
                load(op[-1].lower(), read(op[1].lower()))
            case "XBA", "imp":
                assign("a", f"({read('a')} << 8) | (a >> 8)", min(65535, bound("a") << 8))
                assign("zero", "(a & 255) == 0")
                assign("negative", "(a >> 7) & 1")
            case ("INC" | "DEC" | "INX" | "DEX" | "INY" | "DEY"), "imp":
                reg = "a" if op in ("INC", "DEC") else op[-1].lower()
                load(reg, read(reg)+(" + 1" if op.startswith("IN") else " - 1"))
            case ("INC" | "DEC"), "abs" if value in writes:
                load("result", operand()+(" + 1" if op == "INC" else " - 1"))
                lines.append(writes[value].format(value=read("result")))
            case ("AND" | "ORA" | "EOR"), _:
                rhs = operand()
                operator = {"AND": "&", "ORA": "|", "EOR": "^"}[op]
                expr = f"{read('a')} {operator} ({rhs})"
                if m8:
                    load_low(expr)
                else:
                    maximum = min(bound("a"), bound(rhs)) if op == "AND" else 65535
                    load("a", expr, maximum)
            case ("CMP" | "CPX" | "CPY"), _:
                reg = read("a" if op == "CMP" else op[-1].lower())
                rhs = operand()
                assign("zero", f"{reg} == ({rhs})")
                assign("carry", "1" if rhs == "0" else f"{reg} >= ({rhs})", 1)
                assign("negative", f"(uint16_t)({reg} - ({rhs})) >> 15")
            case ("ASL" | "LSR"), "imp":
                assign("carry", read("a")+(" >> 15" if op == "ASL" else " & 1"))
                if op == "ASL":
                    load("a", "a << 1", min(65535, bound("a")*2))
                else:
                    load("a", "a >> 1", bound("a")//2)
            case ("ROL" | "ROR"), ("imp" | "abs"):
                src = read("a") if mode == "imp" else operand()
                assign("rotated", src)
                if op == "ROL":
                    expr, shifted = f"(rotated << 1) | {read('carry')}", "rotated >> 15"
                else:
                    expr, shifted = f"(rotated >> 1) | ({read('carry')} << 15)", "rotated & 1"
                if mode == "imp":
                    load("a", expr)
                elif value in writes:
                    assign("result", expr)
                    lines.append(writes[value].format(value="result"))
                    assign("negative", "result >> 15")
                    assign("zero", "result == 0")
                else:
                    reject("unbound rotate write")
                assign("carry", shifted, 1)
            case ("CLC" | "SEC"), "imp":
                assign("carry", "0" if op == "CLC" else "1")
            case ("ADC" | "SBC"), _:
                rhs = read("product") if mode == "product" else operand()
                if op == "SBC":
                    rhs = f"(0xffffu ^ ({rhs}))"
                maximum = bound("a")+bound(rhs)+bound("carry")
                assign("sum", f"(uint32_t){read('a')} + ({rhs}) + {read('carry')}")
                assign("overflow", f"(~(a ^ ({rhs})) & (a ^ sum) & 0x8000u) >> 15")
                assign("carry", "sum >> 16", 1)
                load("a", "(uint16_t)sum", min(65535, maximum))
            case ("BEQ" | "BNE" | "BCC" | "BCS" | "BMI" | "BPL" | "BVS" | "BVC" | "BRA"), "rel8":
                dest = pc+2+value
                target = f"goto L{dest:06x};"
                if op != "BRA":
                    flag = read({"BEQ": "zero", "BNE": "zero", "BCC": "carry", "BCS": "carry",
                                 "BMI": "negative", "BPL": "negative",
                                 "BVS": "overflow", "BVC": "overflow"}[op])
                    target = f"if ({'!' if op in ('BNE', 'BCC', 'BPL', 'BVC') else ''}{flag}) {target}"
                lines.append(target)
                taken = defined.copy()
                if index and op in ("BCC", "BCS") and pc not in targets:
                    _, prev, form, limit = code[index-1]
                    if prev in ("CMP", "CPX", "CPY") and form in ("immm", "immx") and limit:
                        name = "a" if prev == "CMP" else prev[-1].lower()
                        narrower = defined if op == "BCS" else taken
                        narrower[name] = min(narrower[name], limit-1)
                edge(dest, taken)
                targets.add(dest)
            case "JMP", "abs":
                dest = (pc & 0xff0000) | value
                lines.append(f"goto L{dest:06x};")
                edge(dest)
                targets.add(dest)
            case ("JSL", "absl") | ("JSR", "abs") if leaf.probe:
                target = value if op == "JSL" else (pc & 0xff0000) | value
                child = leaf.callees.get(target)
                if not child or child.ret != ("RTL" if op == "JSL" else "RTS"):
                    reject("unresolved call ABI")
                if (8 if m8 else 16) not in child.entry_m:
                    reject("unproven callee entry width")
                m8 = False
                defined.pop("factor", None)
                # Scalars are gathered afresh at each call, then scattered
                # back to the parent. Never alias the caller's private DP.
                args = [f"out[0] - {frame_size}", "0", flags()]
                args.extend(leaf.reads[addr] for addr in child.reads)
                args.extend(read(local(pos, 2)) for pos in child.dp_args)
                lines.append("{")
                lines.append("    uint16_t nested[] = {" + ", ".join(args) + "};")
                assign("a", f"leaf_{target:06x}({read('a')}, {read('x')}, {read('y')}, nested)")
                assign("x", "nested[0]")
                assign("y", "nested[1]")
                restore("nested[2]")
                for i, addr in enumerate(child.reads, 3):
                    lines.append(leaf.writes[addr].format(value=f"nested[{i}]"))
                lines.append("}")
            case "JSL", "absl" if value in leaf.calls and not leaf.probe:
                # Callee restores caller D and widths, preserves private
                # words, but promises no register or arithmetic flag result.
                call = leaf.calls[value]
                lines.append(call.statement.format(*(read(name) for name in call.arguments)))
                defined = {k: v for k, v in defined.items() if k.startswith("local_")}
            case ("PLD" | "RTS" | "RTL"), "imp" if index == len(code)-1 or (
                    leaf.frameless and op == leaf.ret and pc in leaf.exits):
                if probe_exit_m8 and not m8:
                    reject("inconsistent M8 return")
                if stack or multiply is not None:
                    reject("unbalanced temporary stack or multiplier")
                if leaf.probe:
                    # PLD sets N/Z from restored D ($0100..$1FEF). A direct
                    # return leaves the last instruction's N/Z untouched.
                    status = flags() if leaf.frameless else f"{read('carry')} | ({read('overflow')} << 6)"
                    lines.extend([f"out[0] = {read('x')};", f"out[1] = {read('y')};",
                                  f"out[2] = {status};"])
                lines.append(f"return {read('a')};" if leaf.returns_a else "return;")
            case _:
                reject("unsupported instruction or flag effect")
        if op not in ("JMP", "BRA", "PLD", "RTS", "RTL"):
            edge(code[index+1][0])
        emitted.append((pc, lines))
    if targets - {pc for pc, _ in emitted}:
        raise UnsupportedLeaf(f"${leaf.start:06X}: branch into operand or return")
    out = [leaf.signature, "{"]
    if not saved:
        out.append(f"    (void){unused_input};")
    for address, size in tables.items():
        offset = address-0xc00000
        values = ",".join(map(str, image[offset:offset+size]))
        out.append(f"    static const uint8_t rom_{address:06x}[] = {{{values}}};")
    unused_flags = {"carry", "zero", "negative", "overflow"} - consumed
    for name in sorted(locals_used - unused_flags):
        kind = "uint32_t" if name == "sum" else "uint16_t"
        init = " = "+inputs[name] if name in inputs else ""
        out.append(f"    {kind} {name}{init};")
    for pc, lines in emitted:
        if pc in targets:
            out.append(f"L{pc:06x}:")
        out.extend("    "+line for line in lines if line.split()[0] not in unused_flags)
    out.append("}")
    return "\n".join(out)+"\n"
