"""AOT probe lowering for callers with bounded, contiguous field windows.

No opcode dispatch or address-space image at run time. Each memory site
is lowered to a fixed slot or a checked offset into a declared byte array.
The result frame is published only on a successful, balanced return.
"""
from dataclasses import dataclass

from tools.port import record_contracts, stride_contracts
from tools.port.native_leaf import UnsupportedLeaf, decode, frame_setup
from tools.port.routine_probe import PROBE_D


@dataclass(frozen=True)
class Plan:
    kind: str
    slots: tuple
    packed: bool
    sentinel: bool
    cases: int
    bounds: tuple
    table: int = 0

    @property
    def columns(self):
        # Only host bindings contain table bytes. A recipe and its generated
        # source carry column geometry, never extracted game content.
        if self.kind == "stats":
            return ((0xd55000, 39, 31, 4, 64),)
        if self.kind == "permission":
            return ((0xd55000, 39, 28, 2, 64), (0xc458ab, 2, 0, 2, 3))
        if self.kind == "threshold":
            return ((self.table, 15, 6, 4, 64),)
        return ()

    def constants(self, image):
        words = []
        for base, stride, start, span, count in self.columns:
            for i in range(count):
                offset = base-0xc00000+i*stride+start
                if offset < 0 or offset+span > len(image):
                    raise UnsupportedLeaf("missing read-only column")
                for j in range(offset, offset+span, 2):
                    words.append(image[j] | image[j+1] << 8)
        return tuple(words)

    def invalid(self):
        words = (0x5aa5,)*len(self.slots)
        for lo, hi in self.bounds:
            for a in (lo-1, hi+1):
                if 0 <= a <= 65535:
                    yield a, 4, words
        if self.kind in ("permission", "threshold"):
            yield 1, 64, words
        if self.kind == "threshold":
            yield 3, 0, words
        if self.kind in ("repeat", "recording"):
            _, _, valid = self.sample(0, 0, 0, words)
            bad = [(PROBE_D+133, 0x3001), (PROBE_D+135, 0x7f)]
            if self.kind == "repeat":
                bad.extend([(0x4212, 1), (PROBE_D+123, 0), (PROBE_D+129, 1)])
            for addr, value in bad:
                w = list(valid)
                w[self.slots.index(addr)] = value
                yield 0, 0, tuple(w)
        if self.kind == "forward":
            yield 8, 0, words
            yield 0, 0, (0,)*len(words)

    def sample(self, n, a, x, inputs):
        w = list(inputs)
        row = n // 16

        def put(addr, value):
            if addr in self.slots:
                w[self.slots.index(addr)] = value
            else:
                byte(addr, value & 255)
                byte(addr+1, value >> 8)

        def byte(addr, value):
            shift = 8*(addr & 1)
            j = self.slots.index(addr & ~1)
            w[j] = (w[j] & ~(255 << shift)) | (value << shift)

        if self.kind in ("pointer", "record", "export", "import", "length", "position"):
            selector, record = row % 8, row//8 % 4
            for i in range(8):
                value = (record+i-selector) % 4
                if self.packed:
                    byte(0x88e4+i, value)
                else:
                    put(0x88e4+2*i, value)
            if self.kind == "position":
                a = selector
            elif self.kind == "import":
                a = 0x9c8a
                put(a, selector if row < 32 else 65535)
                if row >= 40:
                    put(a, selector)
                    put(0x88e4+2*selector, 65535)
            else:
                put(0x8958, selector if not self.sentinel or row < 32 else 65535)
            if self.kind == "export":
                a = 0x9c8a
            if self.kind == "pointer":
                put(0x88e0, 65535 if row >= 32 else row)
            if self.kind == "length":
                a = selector if row & 32 else 0
                head = 65535 if row >= 64 else selector
                put(0x867b+82*record, head)
        if self.kind in ("length", "forward"):
            if self.kind == "forward":
                a = 65535 if row >= 64 else row % 8
            for i in range(8):
                put(0x89d6+45*i, 65535 if i == (row+row//8) % 8 else (i+1) % 8)
        if self.kind in ("inventory", "equipment"):
            a = 1+row%6
            base = 0x99ce+95*(a-1)
            if self.kind == "inventory":
                x = 17
                for i in range(14):
                    byte(base+35+i, (0 if row//6 % 2 else 17) if i == row//6 % 15 else 53)
            else:
                x = 7
                for i in range(4):
                    byte(base+49+i, 7 if row//6 % 5 == i else 1)
        if self.kind == "predicate":
            a = row%6
            base = 0x9fb8+78*a
            byte(base, int(row//6 != 0))
            byte(base+3, int(row//6 == 1))
            byte(base+17, row//6 % 4)
        if self.kind in ("remove", "clear"):
            put(0x89d2 if self.kind == "remove" else 0x89ce, row % 2)
            if self.kind == "remove":
                put(0x89d0, 65535 if row >= 48 else row//2 % 8)
            else:
                if row >= 54:
                    put(0x89ce, 65535)
                put(0xad56, row//2 % 9)
                put(0xad58, row//2 % 9)
            for i in range(16):
                byte(0xad7a+i, (row//16+i) % 6)
        if self.kind == "party":
            byte(0x98a4, row % 7)
            for i in range(6):
                byte(0x986f+i, i+1)
                byte(0x99dc+95*i, row % 3)
                for j in range(6):
                    put(0x9a11+95*i+2*j, int(i == row//7 % 7 and j == n % 6))
        if self.kind == "cap":
            a = 0x9fb8
            byte(a+14, row % 3 == 2)
            byte(a+15, row % 3 == 1)
            byte(a+16, row//3 % 6)
            if row >= 48:
                x = 0
        if self.kind in ("priority", "lowest"):
            if self.kind == "priority":
                a, x = row%7, 2
            for i in range(6):
                byte(0x986f+i, (row+i) % 6)
            for i in range(4):
                base = 0x99ce+95*i
                byte(base+94, int(row % 3 == 0))
                byte(base+14+row%7, 2)
                put(base+71, (row+i)%5)
                put(base+10, 64)
        if self.kind == "unlink":
            for i in range(6):
                base = 0x9fb8+78*i
                byte(base, (row+i) % 2)
                byte(base+2, row % 3 == 0)
                byte(base+3, row % 3 == 1)
                byte(base+4, (row+i) % 6)
        if self.kind == "bits":
            a, x = 1+row%64, row//64
        if self.kind == "stats":
            a = 1+row%6
            base = 0x99ce+95*(a-1)
            for i in range(14):
                byte(base+35+i, (n+7*i) % 64)
            for i in range(4):
                byte(base+49+i, (1+(row+i) % 14) if (row//6 >> i) & 1 else 0)
        if self.kind == "permission":
            a, x = 1+row%6, row//6
        if self.kind == "threshold":
            a, x = (1, 2, 4)[row%3], row//3
        if self.kind in ("recording", "repeat"):
            def dp(offset, value):
                put(PROBE_D+offset, value)
            dp(123, 0x4000 | (0x8000 if row%4 else 0))
            dp(133, 0x7ffe if row & 4 else 0x3000)
            dp(135, 0x7e)
            dp(137, (0, 1, 254, 65535)[row//8 % 4])
            current = w[self.slots.index(PROBE_D+119)] | w[self.slots.index(PROBE_D+121)]
            dp(139, current if row%4 == 1 else current ^ 0x8000)
            if self.kind == "repeat":
                put(0x4212, row*2)
                put(0x436c, row//32)
                dp(129, (0, 2, 0x8000, 0x8001)[row%4])
                for channel in (0, 2):
                    held = w[self.slots.index(PROBE_D+119+channel)] & 65520
                    state = (row//4+channel) % 3
                    dp(101+channel, held if state else held ^ 0x8000)
                    dp(113+channel, 0 if state == 1 else 3)
        return a, x, tuple(w)


def domain(code, helpers):
    """Choose test data and arrays from data accesses, not caller PCs."""
    ops = [row[1:] for row in code]
    values = {v for _, _, v in ops}
    indexed = {v for _, mode, v in ops if mode in ("absx", "absy")}
    windows, bounds = [], []
    cases = 1024
    sentinel = ("CMP", "immm", 65535) in ops
    if helpers == {"countdown", "recording"} and 0x7e436c in values:
        kind = "repeat"
        windows = [(PROBE_D+101, 40)]
    elif not helpers and ops.count(("STA","dpindl",133)) == 3 and len(code) == 31:
        kind = "recording"
        windows = [(PROBE_D+119, 22), (0x3000, 6), (0x7ffe, 6)]
    elif values.intersection((0xf82915, 0xd58a50)) and indexed == {0x99d3}:
        kind, bounds, cases = "threshold", [(1, 4)], 3072
        windows = [(0x99ce, 4*95)]
    elif 0xd55000 in values and 0x99f1 in values and ("LDY","immx",95) in ops:
        kind, bounds, cases = "stats", [(1, 6)], 1536
        windows = [(0x99ce, 6*95)]
    elif 0xd55000 in values and 0xc458ab in values:
        kind, bounds, cases = "permission", [(1, 6)], 6144
    elif "pointer" in helpers:
        kind = "pointer"
        windows = [(0x85fe, 5*82)]
    elif "count" in helpers and len(ops) == 2:
        kind, cases = "forward", 1040
    elif 82 in values and ("signed" in helpers or 0x88e4 in indexed):
        windows = [(0x8650, 4*82), (0x88e4, 16)]
        if "count" in helpers:
            kind, cases = "length", 1056
        elif ops[0] == ("STY","dp",2) and 0x865e in indexed:
            kind, bounds = "position", [(0, 7)]
        elif 0x865e in indexed and ("STA","absx",0) in ops:
            kind, bounds = "export", [(0x9c8a, 0x9c8a)]
            windows.append((0x9c8a, 12))
        elif 0x865e in indexed and ("LDA","absy",0) in ops and 0x88e4 in indexed:
            kind, bounds = "import", [(0x9c8a, 0x9c8a)]
            windows.append((0x9c8a, 12))
        elif 0x8958 in values and len(code) <= 22:
            kind = "record"
        else:
            raise UnsupportedLeaf("unbound record input")
    elif 0x99f1 in values and ("LDY","immx",95) in ops and 14 in values and len(code) < 40:
        kind, bounds, cases = "inventory", [(1, 6)], 2880
        windows = [(0x99ce, 6*95)]
    elif indexed == set(range(0x99ff, 0x9a03)):
        kind, bounds = "equipment", [(1, 6)]
        windows = [(0x99ce, 6*95)]
    elif indexed == {0x9fb8, 0x9fbb, 0x9fc9}:
        kind, bounds = "predicate", [(0, 5)]
        windows = [(0x9fb8, 6*78)]
    elif indexed == {0xad7a, 0xad82, 0x9ff6}:
        kind = "remove" if 0x89d0 in values else "clear"
        windows = [(0xad7a, 18), (0x9fb8, 6*78)]
    elif {14,15,16} <= indexed and indexed.intersection((0x9a15, 0x9a1b)):
        kind, bounds = "cap", [(0x9fb8, 0x9fb8)]
        windows = [(0x9fb8, 30), (0x99ce, 6*95), (0x983c, 12)]
    elif {0x986f, 0x9a2c, 0x9a15} <= indexed:
        kind = "priority" if 0 in indexed else "lowest"
        bounds = [(0, 6)] if kind == "priority" else []
        windows = [(0x986e, 8), (0x99ce, 4*95+2)]
    elif {0x9fb8, 0x9fba, 0x9fbb, 0x9fbc, 0x14} <= indexed:
        kind = "unlink"
        windows = [(0x9fb8+i*78, 6) for i in range(6)]+[(0x99ce, 6*95)]
    elif 0x986f in indexed and 0x98a4 in values and 0x99ce in values and len(code) < 75:
        kind = "party"
        windows = [(0x986e, 8), (0x99ce, 6*95)]
    elif indexed == {0, 0x2baa} and 0x99dc in values:
        kind, cases = "reset", 512
        windows = [(0x2baa, 60), (0x99ce, 6*95)]
    elif 0xc4562f in values and 0x9c08 in values:
        kind, bounds, cases = "bits", [(1, 64)], 2048
        windows = [(0x9c08, 8)]
    elif 0x8968 in values and indexed == {0}:
        kind = "digits"
        windows = [(0x8966, 4)]
    elif not indexed and ("STA","absl",0x4202) in ops:
        kind = "multiply"
    else:
        raise UnsupportedLeaf("no bounded window domain")
    return kind, windows, tuple(bounds), cases, sentinel


def child_contract(calls, target):
    child = calls.scan(target)
    code = decode(calls.image, child)
    if child.ret == "RTS" and child.entry_m == (8,) and child.end-target == 59 and (
            [row[1:] for row in code[:7]] == [
                ("REP","imm8",48), ("LDA","dp",123), ("BEQ","rel8",42), ("AND","immm",16384),
                ("BEQ","rel8",37), ("DEC","dp",129), ("BNE","rel8",43)]):
        return "countdown", (PROBE_D+123, PROBE_D+129), ""
    if 16 not in child.entry_m or len(child.exits) > 2:
        raise UnsupportedLeaf("window helper width")
    if child.ret == "RTS" and not calls.edges[target] and ("STA","dpindl",133) in [i[1:] for i in code]:
        plan, short, body = compile_window(calls, child)
        if plan.kind != "recording" or short:
            raise UnsupportedLeaf("recording ABI")
        # Private helper uses an out-of-band failure bit, never a valid A value.
        text = body.replace("return 65535u;", "{ out[2]=256u; return 65535u; }")
        return "recording", plan.slots, text.replace("rule_", "leaf_")
    if (child.bare and child.ret == "RTL" and [ins[1:] for ins in code] == [
            ("TAX","imp",0), ("LDA","absx",0x88e4), ("AND","immm",255),
            ("BIT","immm",128), ("BEQ","rel8",3), ("ORA","immm",65280), ("RTL","imp",0)]):
        return "signed", (), ""
    if child.ret == "RTS":
        pointer = record_contracts.recognize(calls, child, code)
        if pointer and pointer.kind == "pointer":
            return "pointer", pointer.slots, pointer.emit(child.signature)
        counter = stride_contracts.recognize(calls, child, code)
        if counter and counter.kind == "count":
            return "count", counter.slots, counter.emit(child.signature)
    leaf, text, cells = calls.resolve(target)
    if leaf.dp_args or leaf.frame_bytes or "static const" in text:
        raise UnsupportedLeaf("unbound helper memory")
    return "scalar", cells, text


def flow_shapes(code, edges):
    """Prove width and temporary stack at every join, including loop headers."""
    incoming = {}
    positions = {pc: i for i, (pc, *_) in enumerate(code)}
    pending = [(0, False, ())]
    while pending:
        i, short, stack = pending.pop()
        pc, op, mode, val = code[i]
        if (op in ("SEP", "REP") and val == 32) or (op == "REP" and val == 48):
            short = op == "SEP"
        if pc in incoming:
            if incoming[pc] != (short, stack):
                raise UnsupportedLeaf("width or stack join")
            continue
        incoming[pc] = short, stack
        if op in ("JSR", "JSL"):
            short = False
        if op == "PHA":
            if short or len(stack) >= 2:
                raise UnsupportedLeaf("unsupported push")
            stack = (*stack, pc)
        elif op in ("PLX", "PLY", "PLA"):
            if not stack or (op == "PLA" and short):
                raise UnsupportedLeaf("unsupported pull")
            stack = stack[:-1]
        if pc in edges:
            if edges[pc] not in positions:
                raise UnsupportedLeaf("escaping branch")
            pending.append((positions[edges[pc]], short, stack))
        if i+1 < len(code) and op not in ("BRA", "JMP"):
            pending.append((i+1, short, stack))
    if len(incoming) != len(code):
        raise UnsupportedLeaf("unreachable window site")
    return incoming


def compile_window(calls, leaf):
    code = decode(calls.image, leaf)
    _, frame, saved = frame_setup(calls.image, leaf)
    if frame > 64 or len(code) > 256:
        raise UnsupportedLeaf("window complexity")
    helpers, definitions = {}, {}

    def include(target):
        if target == leaf.start:
            raise UnsupportedLeaf("recursive window")
        if target in helpers:
            return
        kind, cells, text = child_contract(calls, target)
        helpers[target] = kind, cells
        if kind == "scalar":
            for nested in calls.compiled[target][0].callees:
                include(nested)
        if text:
            definitions[target] = "static "+text

    for target in calls.edges[leaf.start].values():
        include(target)
    kinds = {k for k, _ in helpers.values()}
    kind, windows, bounds, cases, sentinel = domain(code, kinds)
    if kind in ("recording", "repeat") and (frame or leaf.ret != "RTS"):
        raise UnsupportedLeaf("controller frame")
    cells = {v for _, slots in helpers.values() for v in slots}
    if "count" in kinds and frame:
        raise UnsupportedLeaf("nested private counter")
    fixed = set()
    if kind == "repeat":
        fixed.add(0x436c)
    for pc, op, mode, v in code:
        if mode == "abs" and op not in ("JMP", "JSR"):
            if v < 8 or 0x1bff <= v < 0x2000 or v >= 65535:
                raise UnsupportedLeaf("reserved window word")
            fixed.add(v)
        if mode == "dp":
            if v >= frame+32 and not (kind in ("recording","repeat") and 101 <= v <= 139):
                raise UnsupportedLeaf("external window DP")
            fixed.add(PROBE_D-frame+v)
    # Merge intersecting spans; an odd word is one byte of each neighbor.
    # Keep explicit callee words as stable ABI anchors.
    for base, length in windows:
        cells.update(range(base, base+length, 2))
    if any(v+1 in cells for v in cells):
        raise UnsupportedLeaf("overlapping helper layout")
    for pos in sorted(fixed):
        for byte in (pos, pos+1):
            if byte not in cells and byte-1 not in cells:
                if byte+1 in cells:
                    if byte-2 in cells:
                        raise UnsupportedLeaf("unrepresentable packed gap")
                    cells.add(byte-1)
                else:
                    cells.add(byte)
    slots = tuple(sorted(cells))
    if len(slots) > 360 or any(v+1 in cells for v in slots):
        raise UnsupportedLeaf("unsafe window size")
    packed = "signed" in kinds or (kind == "pointer" and 0x88ec not in cells)
    table = 0
    if kind == "threshold":
        tables = {v for _, op, mode, v in code if (op, mode) == ("LDA", "abslx")}
        if len(tables) != 1 or not tables <= {0xf82915, 0xd58a50}:
            raise UnsupportedLeaf("ambiguous threshold column")
        table = tables.pop()
    plan = Plan(kind, slots, packed, sentinel, cases, bounds, table)
    index = {v+j: 2*i+j for i, v in enumerate(slots) for j in range(2)}
    lines = []
    emit = lines.append
    reject = "return 65535u;"
    for lo, hi in bounds:
        test = f"first > {hi}u" if lo == 0 else f"first < {lo}u || first > {hi}u"
        emit(f"if ({test}) {reject}")
    if kind in ("permission", "threshold"):
        emit(f"if (second >= 64u) {reject}")
    if kind == "threshold":
        emit(f"if (first == 3u) {reject}")
    count = len(slots)
    emit(f"uint16_t w[{count}];")
    emit(f"for (unsigned i=0; i<{count}; ++i) w[i]=out[i+3];")
    if kind in ("repeat", "recording"):
        # DBR=$7E: $4212 is a WRAM input here, not a hardware status port.
        if kind == "repeat":
            emit(f"if (w[{slots.index(0x4212)}]&1u) {reject}")
        pointer = slots.index(PROBE_D+133)
        emit(f"if ((w[{pointer+1}]&255u)!=126u || "
             f"(w[{pointer}]!=12288u && w[{pointer}]!=32766u)) {reject}")
    emit("uint8_t *p=(uint8_t*)w;")
    emit(f"uint16_t a={'first' if saved else PROBE_D-frame}, x=second, y=third;")
    emit("uint32_t t=0, b=0, j=0;")
    emit("uint16_t c=out[2]&1u, z=(out[2]>>1)&1u, v=(out[2]>>6)&1u, n=(out[2]>>7)&1u;")
    emit("(void)first; (void)p; (void)t; (void)b; (void)j;")
    if frame:
        emit("c=1; v=0; n=a>>15; z=!a;")
    elif not leaf.bare:
        emit("c=0;")
    branches = {"BEQ":"z", "BNE":"!z", "BCC":"!c", "BCS":"c", "BPL":"!n",
                "BMI":"n", "BVC":"!v", "BVS":"v", "BRA":"1", "JMP":"1"}
    edges = {pc: (pc+2+val if mode == "rel8" else (pc & 0xff0000)+val)
             for pc, op, mode, val in code if op in branches}
    targets = set(edges.values())
    if any(dest <= pc for pc, dest in edges.items()):
        emit("uint16_t fuel=128;")
    if kind == "bits":
        if calls.image[0x4562f:0x45637] != bytes(1 << i for i in range(8)):
            raise UnsupportedLeaf("unproven bit masks")
    product = None
    shapes = flow_shapes(code, edges)
    for i, (pc, op, mode, val) in enumerate(code):
        if pc in targets:
            emit(f"L{pc:x}: ;")
        short, stack = shapes[pc]
        if op in branches:
            dest = edges[pc]
            guard = f"if (!fuel--) {reject} " if dest <= pc else ""
            emit(f"if ({branches[op]}) {{ {guard}goto L{dest:x}; }}")
            continue
        if op in ("JSR", "JSL"):
            target = calls.edges[leaf.start][pc]
            abi, args = helpers[target]
            if short != (abi == "countdown") or product is not None:
                raise UnsupportedLeaf("window call width or stack")
            if abi == "countdown":
                control, timer = (slots.index(v) for v in args)
                emit(f"if (!(w[{control}]&16384u) || w[{timer}]==1u) {reject}")
                emit(f"a=16384; n=--w[{timer}]>>15; z=0;")
                continue
            if abi == "signed":
                emit(f"if (a>=8u) {reject}")
                emit(f"x=a; a=p[{index[0x88e4]}+a];")
                emit("z=a<128u; n=!z; if (n) a|=65280u;")
                continue
            if abi == "count":
                emit("{ uint16_t seen=0, node=a;")
                emit("while (node!=65535u) {")
                emit(f"if (node>=8u || (seen & (1u<<node))) {reject}")
                emit(f"seen|=1u<<node; node=w[{slots.index(args[0])}+node]; }} }}")
                if tuple(slots[slots.index(args[0]):][:8]) != args[:8]:
                    raise UnsupportedLeaf("noncontiguous chain bindings")
            if abi == "pointer":
                selector = slots.index(0x8958)
                emit(f"if (w[{slots.index(0x88e0)}]!=65535u && w[{selector}]>=8u) {reject}")
            gather = "".join(f", w[{slots.index(addr)}]" for addr in args)
            emit(f"{{ uint16_t h[] = {{{PROBE_D-frame},0,c|(z<<1)|(v<<6)|(n<<7){gather}}};")
            emit(f"a=leaf_{target:06x}(a,x,y,h);")
            if abi == "recording":
                emit(f"if (h[2]&256u) {reject}")
            if abi == "pointer":
                emit(f"if (a==65535u) {reject}")
            emit("x=h[0]; y=h[1]; c=h[2]&1; z=(h[2]>>1)&1; v=(h[2]>>6)&1; n=h[2]>>7;")
            for idx, addr in enumerate(args, 3):
                emit(f"w[{slots.index(addr)}]=h[{idx}];")
            emit("}")
            continue
        if (op in ("REP","SEP") and val == 32) or (op == "REP" and val == 48):
            short = op == "SEP"
            continue
        if op == "NOP":
            continue
        if op in ("CLC","SEC"):
            emit(f"c={int(op == 'SEC')};")
            continue
        if op in ("PLD","RTL","RTS"):
            if i != len(code)-1 or stack or product is not None:
                raise UnsupportedLeaf("unbalanced return")
            if op == "PLD":
                emit("n=z=0;")
            emit(f"for (unsigned i=0; i<{count}; ++i) out[i+3]=w[i];")
            emit("out[0]=x; out[1]=y; out[2]=c|(z<<1)|(v<<6)|(n<<7);")
            emit("return a;")
            continue
        reg = op[-1].lower() if op in ("LDX","LDY","STX","STY","CPX","CPY","TAX","TAY",
                                        "TXY","TYX","INX","INY","DEX","DEY","PLX","PLY") else "a"
        width = 8 if short and reg == "a" else 16
        mask, sign = (1 << width)-1, 1 << (width-1)
        value = f"({reg}&{mask}u)"
        if mode == "dpindl" and kind == "recording" and op == "STA" and val == 133 and width == 16:
            emit(f"j=w[{pointer}];")
            emit(f"if (j>=12288u && j<=12292u) j=j-12288u+{index[0x3000]}u;")
            emit(f"else if (j>=32766u && j<=32770u) j=j-32766u+{index[0x7ffe]}u;")
            emit("else "+reject)
        elif mode == "dpx" and kind == "repeat" and 101 <= val <= 119 and width == 16:
            emit(f"if (x!=0 && x!=2) {reject}")
            emit(f"j=x+{index[PROBE_D+val]}u;")
            emit("b=p[j]|(p[j+1]<<8);")
        elif mode == "absl" and kind == "repeat" and op == "LDA" and val == 0x7e436c:
            emit(f"b=w[{slots.index(0x436c)}];")
        elif mode in ("absx","absy","dp","abs"):
            if mode in ("absx","absy"):
                emit(f"j={mode[-1]}+{val}u;")
                for k, (base, size) in enumerate(windows):
                    emit(("else " if k else "")+f"if (j>={base}u && j<={base+size-width//8}u) "
                         f"j=j-{base}u+{index[base]}u;")
                if not windows:
                    raise UnsupportedLeaf("missing indexed window")
                emit("else "+reject)
            else:
                emit(f"j={index[val if mode == 'abs' else PROBE_D-frame+val]};")
            if op not in ("STA","STX","STY","STZ"):
                emit("b=p[j];" if width == 8 else "b=p[j]|(p[j+1]<<8);")
        elif mode in ("immm","immx"):
            emit(f"b={val}u;")
        elif mode == "abslx" and plan.columns and op in ("LDA", "AND") and short:
            offset = 2*(3+count)
            for base, stride, start, span, rows in plan.columns:
                if val == base:
                    emit(f"j=x%{stride}u;")
                    test = f"j<{start}u || " if start else ""
                    emit(f"if (x>={stride*rows}u || {test}j>={start+span}u) {reject}")
                    emit(f"b=((uint8_t*)out)[{offset}u+(x/{stride}u)*{span}u+j-{start}u];")
                    break
                offset += span*rows
            else:
                raise UnsupportedLeaf("unknown read-only column")
        elif mode == "abslx" and kind == "bits" and val == 0xc4562f and op == "LDA" and short:
            emit(f"if (x>=8u) {reject}")
            emit("b=1u<<x;")
        elif mode == "absl" and kind == "multiply" and not short and not edges:
            if op == "STA" and val == 0x4202 and product is None:
                emit("uint16_t product=(a&255u)*(a>>8);")
                product = i
                continue
            if (op != "ADC" or val != 0x4216 or product is None
                    or [r[1:3] for r in code[product+1:i]] != [("LDA","abs"), ("NOP","imp"), ("CLC","imp")]):
                raise UnsupportedLeaf("unproven multiplier delay")
            emit("b=product;")
            product = None
        elif mode != "imp":
            raise UnsupportedLeaf("unsupported window operand")
        store = op in ("STA","STX","STY","STZ")
        update = op in ("INC","DEC") and mode != "imp"
        if store:
            emit("t=0;" if op == "STZ" else f"t={reg};")
        elif op in ("LDA","LDX","LDY"):
            emit("t=b;")
        elif op in ("TAX","TAY","TXA","TYA","TXY","TYX"):
            emit(f"t={op[1].lower()};")
        elif op in ("INC","DEC","INX","INY","DEX","DEY"):
            emit(f"t={'b' if update else reg}{'+' if op.startswith('I') else '-'}1u;")
        elif op in ("AND","ORA","EOR"):
            emit("t=a"+{"AND":"&","ORA":"|","EOR":"^"}[op]+"b;")
        elif op in ("LSR","ASL") and mode == "imp":
            emit(f"c=({value}>>{width-1}); t=a<<1;" if op == "ASL" else f"c=a&1; t={value}>>1;")
        elif op in ("ADC","SBC"):
            if op == "SBC":
                emit(f"b^={mask}u;")
            emit(f"t={value}+b+c; c=t>>{width}; v=(~(a^b)&(a^t)&{sign}u)!=0;")
        elif op in ("CMP","CPX","CPY"):
            emit(f"t={value}-b; c={value}>=b;")
        elif op == "PHA" and not short:
            emit(f"uint16_t saved_{pc:x}=a;")
            continue
        elif op in ("PLX","PLY","PLA") and stack and width == 16:
            emit(f"t=saved_{stack[-1]:x};")
        else:
            raise UnsupportedLeaf("unsupported window instruction")
        if store or update:
            emit("p[j]=t;" if width == 8 else "p[j]=t; p[j+1]=t>>8;")
        if not store:
            emit(f"t&={mask}u; n=t>>{width-1}; z=!t;")
            if not update and op not in ("CMP","CPX","CPY"):
                emit("a=(a&65280u)|t;" if width == 8 else f"{reg}=t;")
    name = f"rule_{leaf.start:06x}"
    body = "".join(definitions.values()).replace("leaf_", name+"_helper_")
    signature = leaf.signature.replace("leaf_", "rule_")
    text = "\n".join("    "+s for s in lines).replace("leaf_", name+"_helper_")
    return plan, short, body+signature+"\n{\n"+text+"\n}\n"
