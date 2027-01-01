"""Resolve bounded direct-call graphs bottom up from the patched HiROM trace."""
from collections import defaultdict
from dataclasses import replace

from tools.disasm.opcodes import BRANCHES
from tools.port.native_leaf import Leaf, UnsupportedLeaf, decode, frame_setup, lower, scalar_code


def probe_leaf(start: int, end: int, ret: str, *, frameless=False, bare=False) -> Leaf:
    name = f"leaf_{start:06x}"
    return Leaf(start, end,
                f"uint16_t {name}(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)",
                {"a": "first", "x": "second", "y": "third"},
                {}, {}, {}, ret, probe=True, frameless=frameless, bare=bare)


def bind_probe(image: bytes, leaf: Leaf):
    """Allocate a stable scalar layout for this routine and all its callees."""
    inherited = {addr for child in leaf.callees.values() for addr in child.reads}
    cells = set(inherited)
    frame = frame_setup(image, leaf)[1]
    arguments = set(leaf.dp_args)
    for _, op, mode, address in scalar_code(image, leaf):
        if mode == "words":
            cells.update(address)
        elif mode == "abs" and op not in ("JMP", "JSR"):
            cells.add(address)
        elif ((frame or leaf.bare) and mode == "dp" and frame <= address < frame+16
              and op in ("LDA", "LDX", "LDY", "ADC", "SBC", "CMP", "CPX", "CPY", "AND", "ORA", "EOR")):
            # Host and live contracts both leave sixteen readable bytes
            # above incoming D. No stores, indirect pointers or wraparound.
            arguments.add((address-frame) & ~1)
    # An odd word fully enclosed by two explicit aligned words is a view,
    # not a third independent input. Never change a child's existing ABI
    # or invent bytes outside the caller's declared spans.
    views = frozenset(p for p in cells-inherited if p & 1 and p-1 in cells and p+1 in cells)
    slots = tuple(sorted(cells-views))
    for addr in slots:
        if (addr < 8 or 0x1bff <= addr < 0x2000 or addr == 0xffff
                or (addr-1 in cells and addr-1 not in views)):
            raise UnsupportedLeaf(f"${leaf.start:06X}: overlapping or reserved scalar")
    depth = frame + max(
        (child.frame_bytes for child in leaf.callees.values()), default=0)
    if depth > 0x100:
        raise UnsupportedLeaf(f"${leaf.start:06X}: excessive DP depth")
    reads = {address: f"out[{index}]" for index, address in enumerate(slots, 3)}
    return replace(leaf, reads=reads, writes={key: dest+" = {value};" for key, dest in reads.items()},
                   frame_bytes=depth, word_views=views, dp_args=tuple(sorted(arguments))), slots


class CallGraph:
    """Only emit a caller after every target has a checked native definition."""

    def __init__(self, image, insns):
        self.image, self.insns = image, insns
        self.contracts = defaultdict(set)
        self.callers = defaultdict(list)
        self.targets = {ins.target for ins in insns.values() if ins.target is not None}
        for pc, ins in insns.items():
            if ins.mnem in ("JSR", "JSL") and ins.target is not None:
                self.contracts[ins.target+0xc00000].add((ins.mnem, ins.m, ins.x))
                self.callers[ins.target+0xc00000].append(pc)
        self.compiled = {}
        self.blocked = {}
        self.edges = {}

    def passes_word_pair(self, site):
        if any(pc in self.targets for pc in range(site-5, site+1)):
            return False
        for pc, op, pos in ((site-6, "STA", 14), (site-4, "LDA", None), (site-2, "STA", 16)):
            ins = self.insns.get(pc)
            if (not ins or ins.m or ins.x or (ins.mnem, ins.mode, ins.size) != (op, "dp", 2)
                    or (pos is not None and ins.operand != pos)):
                return False
        return True

    def fragments(self, address, size, edges):
        """Trace owned instructions across forward jumps, never the skipped bytes.

        A second width-aware decoder must agree on every byte and entry.
        This path is window-only; scalar lowering still requires a contiguous
        body and a single return convention.
        """
        contracts = self.contracts.get(address, ())
        if len(contracts) != 1 or not 0 < size <= 448:
            raise UnsupportedLeaf("fragment entry")
        op, m8, x8 = next(iter(contracts))
        if m8 or x8:
            raise UnsupportedLeaf("fragment width")
        ret = "RTL" if op == "JSL" else "RTS"
        pending, owned, starts, sites, exits = [address], set(), set(), {}, []
        while pending:
            pc = pending.pop()
            if pc in starts:
                continue
            ins = self.insns.get(pc-0xc00000)
            if (not ins or not address <= pc < address+1024 or ins.size <= 0
                    or pc >> 16 != address >> 16 or ins.x):
                raise UnsupportedLeaf("fragment extent")
            span = range(pc, pc+ins.size)
            if not owned.isdisjoint(span) or any(0x8141 <= v & 65535 < 0x8170 for v in span):
                raise UnsupportedLeaf("fragment overlap")
            owned.update(span)
            starts.add(pc)
            if ins.mnem in ("RTS", "RTL", "RTI"):
                if ins.mnem != ret:
                    raise UnsupportedLeaf("fragment return ABI")
                exits.append(pc)
                continue
            if ins.mnem in ("JSR","JSL"):
                if ins.mode not in ("abs","absl") or ins.target is None:
                    raise UnsupportedLeaf("indirect fragment call")
                target = ins.target+0xc00000
                if target != (ins.operand if ins.mnem == "JSL" else (pc&0xff0000)|ins.operand):
                    raise UnsupportedLeaf("fragment bank")
                sites[pc] = target
            elif ins.mnem in BRANCHES | {"BRA","JMP","JML"}:
                if ins.target is None or ins.mode not in ("abs","rel8"):
                    raise UnsupportedLeaf("indirect fragment jump")
                pending.append(ins.target+0xc00000)
                if ins.mnem in ("BRA","JMP","JML"):
                    continue
            pending.append(pc+ins.size)
        if len(owned) != size or set(sites.values()) != set(edges) or not exits:
            raise UnsupportedLeaf("fragment inventory mismatch")
        pos = address-0xc00000
        prefix = self.image[pos:pos+3]
        leaf = probe_leaf(address,max(owned)+1,ret,frameless=prefix != b"\xc2\x31\x0b",
                          bare=not prefix.startswith(b"\xc2\x31"))
        leaf = replace(leaf,exits=tuple(sorted(exits)))
        if not leaf.frameless and len(exits) != 1:
            raise UnsupportedLeaf("multiple frame restorations")
        code = decode(self.image,leaf,index_gates=True,owned=owned)
        offset = frame_setup(self.image,leaf)[0]
        if {pc for pc in starts if pc >= address+offset} != (
                {row[0] for row in code} | (set() if leaf.frameless else set(exits))):
            raise UnsupportedLeaf("fragment boundaries")
        for pc,op,mode,arg in code:
            ins = self.insns[pc-0xc00000]
            operand = arg & 255 if mode == "rel8" else arg
            if ((ins.mnem,ins.mode,ins.operand or 0) != (op,mode,operand)
                    or ins.op != self.image[pc-0xc00000]):
                raise UnsupportedLeaf("fragment decode")
        self.edges[address] = sites
        return leaf,code

    def scan(self, address, *, index_gates=False):
        contracts = self.contracts.get(address, ())
        start = pc = address-0xc00000
        # REP runs before any operand reads A. Switching from M8 preserves
        # the hidden B byte, so the normalized input is always the full word.
        # X8 is different: the caller has already discarded both high bytes.
        widths = tuple(sorted({8 if m else 16 for _, m, _ in contracts}))
        if (len({op for op, _, _ in contracts}) != 1 or any(x for _, _, x in contracts)
                or (8 in widths and self.image[start:start+2] not in (b"\xc2\x30", b"\xc2\x31", b"\xe2\x20"))):
            raise UnsupportedLeaf("ambiguous or non-16-bit caller")
        call, _, _ = next(iter(contracts))
        ret = "RTL" if call == "JSL" else "RTS"
        sites = self.edges[address] = {}
        furthest = start
        exits = []
        while pc in self.insns and pc-start < 1024:
            ins = self.insns[pc]
            # A conditional edge may jump over a complete early return.
            # Do not consume the next routine unless an actual edge covers
            # it. The lowerer still rejects holes and misaligned joins.
            if ins.mnem in BRANCHES and ins.target is not None:
                furthest = max(furthest, ins.target)
            if ins.mnem in ("JSR", "JSL"):
                if ins.target is None or ins.mode not in ("abs", "absl"):
                    raise UnsupportedLeaf(f"${pc+0xc00000:06X}: indirect call")
                target = ins.target+0xc00000
                # A mirrored JSL may have a different program bank.
                if ins.mnem == "JSL" and ins.operand != target:
                    raise UnsupportedLeaf(f"${pc+0xc00000:06X}: noncanonical call bank")
                sites[pc+0xc00000] = target
            pc += ins.size
            if ins.mnem in ("RTS", "RTL", "RTI"):
                if ins.mnem != ret:
                    raise UnsupportedLeaf("different return ABI")
                exits.append(pc-1+0xc00000)
                if pc > furthest:
                    break
        else:
            raise UnsupportedLeaf("incomplete bounded routine")
        # A callee can run under a short-call shim in an ancestor's bank.
        if start & 65535 < 0x8170 and (pc-1) & 65535 >= 0x8141:
            raise UnsupportedLeaf("routine overlaps host probe")
        prefix = self.image[start:start+3]
        candidate = probe_leaf(address, pc+0xc00000, ret, frameless=prefix != b"\xc2\x31\x0b",
                               bare=not prefix.startswith(b"\xc2\x31"))
        candidate = replace(candidate, exits=tuple(exits), entry_m=widths)
        # Require agreement with the independent disassembler, including
        # immediate widths. A missed call must never become operand data.
        decoded = decode(self.image, candidate, index_gates=index_gates)
        for i, (loc, op, mode, _) in enumerate(decoded):
            ins = self.insns.get(loc-0xc00000)
            nxt = decoded[i+1][0] if i+1 < len(decoded) else candidate.end-int(not candidate.frameless)
            if not ins or (op, mode, nxt-loc) != (ins.mnem, ins.mode, ins.size):
                raise UnsupportedLeaf(f"${loc:06X}: inconsistent decode")
        frame = frame_setup(self.image, candidate)[1]
        if (frame and any(row[1:] == ("LDA", "dp", frame+16) for row in decoded)
                and all(self.passes_word_pair(site) for site in self.callers[address])):
            candidate = replace(candidate, dp_args=(16,))
        return candidate

    def resolve(self, address, path=()):
        if address in self.compiled:
            return self.compiled[address]
        if address in self.blocked:
            raise UnsupportedLeaf(self.blocked[address])
        if address in path:
            raise UnsupportedLeaf("recursive call")
        try:
            candidate = self.scan(address)
            children = {}
            inlined = {pc for pc, op, _, _ in scalar_code(self.image, candidate)
                       if op == "SIGNED_BYTE_CALL"}
            for site, target in self.edges[address].items():
                if site in inlined:
                    helper = self.scan(target)
                    if helper.end != target+16 or helper.entry_m != (16,):
                        raise UnsupportedLeaf(f"${site:06X}: inconsistent indexed helper")
                    continue
                try:
                    children[target] = self.resolve(target, path+(address,))[0]
                except UnsupportedLeaf as error:
                    raise UnsupportedLeaf(f"${site:06X} -> ${target:06X}: unresolved callee") from error
            leaf, slots = bind_probe(self.image, replace(candidate, callees=children))
            code = lower(self.image, leaf)
        except UnsupportedLeaf as error:
            self.blocked[address] = str(error)
            raise
        self.compiled[address] = leaf, code, slots
        return self.compiled[address]

    def discover(self):
        for address in sorted(self.contracts):
            try:
                self.resolve(address)
            except UnsupportedLeaf:
                continue
        return {f"leaf_{addr:06x}": row for addr, row in self.compiled.items()}
