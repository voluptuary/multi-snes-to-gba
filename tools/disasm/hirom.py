"""Profile-driven FastROM HiROM front end for the native compiler."""
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from subprocess import run
from types import SimpleNamespace

from .emit import Emitter
from .opcodes import BRANCHES, OPCODES, TERMINATORS, operand_size
from .return_widths import ReturnWidths
from .tracer import Insn


@dataclass
class Graph:
    n: int
    insns: dict[int, Insn] = field(default_factory=dict)
    owner: dict[int, int] = field(default_factory=dict)
    issues: set[str] = field(default_factory=set)
    width_changes: dict[int, tuple[int, int]] = field(default_factory=dict)


def offset(address, size):
    bank = address >> 16
    if bank in (0x7e, 0x7f) or not (bank & 0x40 or address & 0x8000):
        return None
    pc = address & 0x3fffff
    return pc if pc < size else None


def trace(image, roots, returns16, *, infer_returns=False):
    """Follow vectors, known callbacks, branches and calls; keep byte ownership.

    M/X are stored as the two status bits. A call starts a fresh PHP stack;
    the caller resumes under its prior widths except for profile contracts
    or bits proven by the optional interprocedural pass.
    """
    graph = Graph(len(image))
    widths = ReturnWidths(image, offset, returns16) if infer_returns else None
    work = deque((address, flags, ()) for address, flags in roots)
    while work:
        address, flags, stack = work.popleft()
        while True:
            pc = offset(address, graph.n)
            if pc is None:
                graph.issues.add(f"{address:06X} outside cartridge")
                break
            opcode = image[pc]
            op, mode = OPCODES[opcode]
            m, x = bool(flags & 32), bool(flags & 16)
            size = 1 + operand_size(mode, m, x)
            if pc in graph.insns:
                if graph.insns[pc].size != size:
                    graph.issues.add(f"{address:06X} ambiguous immediate width")
                break
            span = range(pc, pc+size)
            if (pc & 65535)+size > 65536 or any(q in graph.owner for q in span):
                graph.issues.add(f"{address:06X} overlapping instructions")
                break
            if op in ("BRK", "COP", "WDM", "STP"):
                graph.issues.add(f"{address:06X} unexpected {op}")
                break
            data = image[pc+1:pc+size]
            v = int.from_bytes(data, "little")
            ins = Insn(pc, address >> 16, opcode, op, mode, size, m, x, v)
            graph.insns[pc] = ins
            graph.owner.update(dict.fromkeys(span, pc))
            bank = address & 0xff0000
            nxt = bank | ((address+size) & 65535)
            if op == "REP":
                flags &= ~v
            elif op == "SEP":
                flags |= v
            elif op == "PHP":
                stack += (flags,)
            elif op == "PLP":
                if not stack:
                    graph.issues.add(f"{address:06X} unknown restored flags")
                else:
                    flags, stack = stack[-1], stack[:-1]
            target = None
            if op in BRANCHES or op in ("BRA", "BRL"):
                target = bank | ((nxt+int.from_bytes(data, "little", signed=True)) & 65535)
            elif op in ("JMP", "JML", "JSR", "JSL"):
                if mode in ("abs", "absl"):
                    target = bank | v if mode == "abs" else v
                else:
                    graph.issues.add(f"{address:06X} indirect {op}")
            if target is not None:
                ins.target = offset(target, graph.n)
                call = op in ("JSR", "JSL")
                work.append((target, flags, () if call else stack))
                if call:
                    prior = flags & ~returns16.get(target, 0)
                    flags = widths.resume(target, op, flags) if widths else prior
                    if flags != prior:
                        graph.width_changes[pc] = prior & 0x30, flags & 0x30
            if op in TERMINATORS:
                break
            address = nxt
    return graph


class HiROMEmitter(Emitter):
    """Emit code as assembly and keep unclassified gaps outside the GBA link."""

    def __init__(self, image, graph):
        self.rom, self.t = image, graph
        self.labels = SimpleNamespace(by_pc={p: f"L{0xc00000+p:06X}" for p in graph.insns},
                                      ref=lambda *_: None)

    def instruction(self, ins):
        if ins.mode == "absindx":
            return f"{ins.mnem} (${ins.operand:04X},x)"
        if ins.target in self.t.insns and ins.mode in ("abs", "absl"):
            dest = ins.operand if ins.mode == "absl" else ins.k << 16 | ins.operand
            if dest == 0xc00000 + ins.target:
                suffix = ".w" if ins.mode == "abs" else ""
                return f"{ins.mnem}{suffix} {self.labels.by_pc[ins.target]}"
        return self.fmt_insn(ins) or self.raw(ins.pc, ins.size)

    def rebuild(self, folder: Path, asar: Path, *, banked=False):
        entry = "main.asm" if banked else "source.asm"
        data = "unclassified.bin" if banked else "data.bin"
        chunks = bytearray()
        starts = iter(sorted(self.t.insns))
        pc = next(starts, len(self.rom))
        with (folder / entry).open("w") as main:
            print("hirom", file=main)
            for bank in range(0, len(self.rom), 65536):
                end = min(bank+65536, len(self.rom))
                lines = [f"org ${0xc00000+bank:06X}\n"]
                cursor = bank
                while cursor < end:
                    if cursor == pc:
                        ins = self.t.insns[pc]
                        lines.append(f"{self.labels.by_pc[pc]}: {self.instruction(ins)}\n")
                        cursor += ins.size
                        pc = next(starts, len(self.rom))
                    else:
                        stop = min(pc, end)
                        begin = len(chunks)
                        chunks.extend(self.rom[cursor:stop])
                        lines.append(f'incbin "{data}":${begin:X}..${len(chunks):X}\n')
                        cursor = stop
                if banked:
                    name = f"bank{0xc0+(bank >> 16):02X}.asm"
                    (folder / name).write_text("".join(lines))
                    print(f'incsrc "{name}"', file=main)
                else:
                    main.writelines(lines)
        (folder / data).write_bytes(chunks)
        output = folder / "rebuilt.sfc"
        output.write_bytes(b"")
        run([str(asar.resolve()), "--no-title-check", "--fix-checksum=off", entry, output.name],
            check=True, cwd=folder)
        rebuilt = output.read_bytes()
        if rebuilt != self.rom:
            i = next((i for i, (a, b) in enumerate(zip(self.rom, rebuilt)) if a != b),
                     min(len(rebuilt), len(self.rom)))
            raise ValueError(f"rebuild ${0xc00000+i:06X}: expected {self.rom[i:i+4].hex()}, "
                             f"got {rebuilt[i:i+4].hex()}")
        return output
