"""Infer forced native M/X bits from a bounded call graph."""
from .opcodes import BRANCHES, OPCODES, TERMINATORS, operand_size


ALL = frozenset((0, 0x10, 0x20, 0x30))


class ReturnWidths:
    """Bounded interprocedural analysis, not a CPU execution path.

    Specialize each summary to the caller's M/X set, not its other flags.
    Opaque callees and PLP lose both facts; REP/SEP can establish them
    again. A width-dependent immediate
    must have one length on every path reaching its instruction. Only bits
    common to *all* possible return states can override the caller's trace.
    """

    def __init__(self, image, offset, contracts):
        self.image, self.offset, self.contracts = image, offset, contracts
        self.cache = {}
        self.active = set()

    def summary(self, target, ret, incoming=ALL):
        if target in self.contracts:
            return frozenset(p & ~self.contracts[target] for p in ALL)
        key = target, ret, incoming
        if key in self.active or len(self.active) >= 24:
            return ALL
        if key not in self.cache:
            self.active.add(key)
            try:
                self.cache[key] = self.walk(target, ret, incoming)
            finally:
                self.active.remove(key)
        return self.cache[key]

    def walk(self, target, ret, incoming):
        pending = [(target, incoming)]
        seen, sizes, owner, exits = set(), {}, {}, set()
        while pending:
            addr, states = pending.pop()
            if (addr, states) in seen:
                continue
            if len(seen) >= 1024:
                return ALL
            seen.add((addr, states))
            pc = self.offset(addr, len(self.image))
            if pc is None:
                return ALL
            op, mode = OPCODES[self.image[pc]]
            widths = {1 + operand_size(mode, p & 32, p & 16) for p in states}
            if len(widths) != 1:
                return ALL
            size = widths.pop()
            if (sizes.setdefault(pc, size) != size or (pc & 65535)+size > 65536
                    or pc+size > len(self.image)
                    or any(owner.setdefault(p, pc) != pc for p in range(pc, pc+size))):
                return ALL
            data = self.image[pc+1:pc+size]
            arg = int.from_bytes(data, "little")
            bank = addr & 0xff0000
            nxt = bank | ((addr+size) & 65535)
            if op == ret:
                exits.update(states)
                continue
            if op == "REP":
                states = frozenset(p & ~arg for p in states)
            elif op == "SEP":
                states = frozenset(p | (arg & 0x30) for p in states)
            elif op == "PLP":
                states = ALL
            elif op in BRANCHES or op in ("BRA", "BRL"):
                dest = bank | ((nxt+int.from_bytes(data, "little", signed=True)) & 65535)
                pending.append((dest, states))
                if op in ("BRA", "BRL"):
                    continue
            elif op in ("JSL", "JSR", "JMP", "JML"):
                if mode not in ("abs", "absl"):
                    return ALL
                dest = bank | arg if mode == "abs" else arg
                if op in ("JMP", "JML"):
                    pending.append((dest, states))
                    continue
                states = self.summary(dest, "RTL" if op == "JSL" else "RTS", states)
            elif op in TERMINATORS or op in ("XCE", "BRK", "COP", "WDM", "STP"):
                return ALL
            pending.append((nxt, states))
        return frozenset(exits) if exits else ALL

    def resume(self, target, call, flags):
        states = self.summary(target, "RTL" if call == "JSL" else "RTS", frozenset((flags & 0x30,)))
        for bit in (0x10, 0x20):
            if all(p & bit for p in states):
                flags |= bit
            elif not any(p & bit for p in states):
                flags &= ~bit
        return flags
