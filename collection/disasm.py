"""Trace EarthBound HiROM entry points and verify independently assembled banks."""
from collections import deque
from pathlib import Path
from subprocess import run
from types import SimpleNamespace

from tools.disasm.emit import Emitter
from tools.disasm.opcodes import OPCODES, BRANCHES, TERMINATORS, operand_size
from tools.disasm.tracer import Insn

GAMES = {"ebbr": "01 EBBR.sfc", "ebgsb": "02 EBGSB.sfc"}


def offset(addr):
    bank = addr >> 16
    if bank in (0x7e, 0x7f) or not (bank & 0x40 or addr & 0x8000):
        return None
    return addr & 0x3fffff


def trace(rom):
    if len(rom) != 0x400000 or rom[0xffd5] != 0x31:
        raise ValueError("Expected a 4 MiB FastROM HiROM")
    todo = deque()
    for vector in (0xfffc, 0xffea, 0xffee):
        todo.append((int.from_bytes(rom[vector:vector+2], "little"), 0x30, ()))
    if rom[0x8518:0x851c] == bytes.fromhex("6c200060"):
        todo.append((0xc0851b, 0, ()))  # default callback via JMP ($0020)
    # Both action-script opcode tables execute via JSR (table,X) in bank $80.
    # Read the pointers from each patch, since handlers may have moved.
    for p in range(0x9558, 0x95f2, 2):
        target = int.from_bytes(rom[p:p+2], "little")
        if not 0x8000 <= target < 0xffc0:
            raise ValueError(f"Unexpected action pointer at {p:04x}")
        todo.append((0x800000 | target, 0, ()))
    insns, owner, issues = {}, {}, set()
    while todo:
        addr, flags, stack = todo.popleft()
        while True:
            p = offset(addr)
            if p is None:
                issues.add(f"{addr:06X} outside cartridge")
                break
            op = rom[p]
            name, mode = OPCODES[op]
            m, x = bool(flags & 32), bool(flags & 16)
            size = 1 + operand_size(mode, m, x)
            if p in insns:
                if size != insns[p].size:
                    issues.add(f"{addr:06X} ambiguous immediate width")
                break
            if (p & 65535) + size > 65536 or any(q in owner for q in range(p, p+size)):
                issues.add(f"{addr:06X} overlapping instructions")
                break
            if name in ("BRK", "COP", "WDM", "STP"):
                issues.add(f"{addr:06X} unexpected {name}")
                break
            raw = rom[p+1:p+size]
            v = int.from_bytes(raw, "little")
            i = Insn(p, addr >> 16, op, name, mode, size, m, x, v)
            insns[p] = i
            for q in range(p, p+size):
                owner[q] = p
            bank = addr & 0xff0000
            nxt = bank | ((addr + size) & 65535)
            if name == "REP":
                flags &= ~v
            elif name == "SEP":
                flags |= v
            elif name == "PHP":
                stack += (flags,)
            elif name == "PLP":
                if stack:
                    flags, stack = stack[-1], stack[:-1]
                else:
                    issues.add(f"{addr:06X} unknown restored flags")
            target = None
            if name in BRANCHES or name in ("BRA", "BRL"):
                target = bank | ((nxt + int.from_bytes(raw, "little", signed=True)) & 65535)
            elif name in ("JMP", "JML", "JSR", "JSL"):
                if mode in ("abs", "absl"):
                    target = bank | v if mode == "abs" else v
                else:
                    issues.add(f"{addr:06X} indirect {name}")
            if target is not None:
                i.target = offset(target)
                # Calls provisionally preserve widths. Keep PHP/PLP local to a routine.
                todo.append((target, flags, () if name in ("JSR", "JSL") else stack))
                if name == "JSL" and target == 0xc08756:
                    flags &= ~0x20  # vblank wait ends in REP #$20
                if name == "JSL" and target in (0xc085b7, 0xc08616, 0xc0862e, 0xc08f15, 0xc08744, 0xc088b1):
                    # VRAM transfer and memory fill return with both widths at 16.
                    flags &= ~0x30
            if name in TERMINATORS:
                break
            addr = nxt
    return SimpleNamespace(insns=insns, owner=owner, issues=issues, n=len(rom),
                           script_entries={int.from_bytes(rom[p:p+2],"little")
                                           for p in range(0x9558,0x95f2,2)})


class HiEmitter(Emitter):
    def __init__(self, rom, trace):
        self.rom, self.t = rom, trace
        self.labels = SimpleNamespace(by_pc={p: f"L{0xc00000+p:06X}" for p in trace.insns},
                                      ref=lambda *_: None)

    def instruction(self, i):
        if i.mode == "absindx":
            return f"{i.mnem} (${i.operand:04X},x)"
        if i.target in self.t.insns and i.mode in ("abs", "absl"):
            dest = i.operand if i.mode == "absl" else i.k << 16 | i.operand
            if dest == 0xc00000 + i.target:
                suffix = ".w" if i.mode == "abs" else ""
                return i.mnem + suffix + " " + self.labels.by_pc[i.target]
        return self.fmt_insn(i) or self.raw(i.pc, i.size)

    def write(self, folder):
        chunks = bytearray()
        starts = iter(sorted(self.t.insns))
        next_code = next(starts, len(self.rom))
        with (folder / "main.asm").open("w") as main:
            print("hirom", file=main)
            for bank in range(64):
                filename = f"bank{bank+192:02X}.asm"
                print(f'incsrc "{filename}"', file=main)
                p = bank << 16
                end = p + 65536
                with (folder / filename).open("w") as out:
                    print(f"org ${0xc00000+p:06X}", file=out)
                    while p < end:
                        if p == next_code:
                            i = self.t.insns[p]
                            print(f"{self.labels.by_pc[p]}: {self.instruction(i)}", file=out)
                            p += i.size
                            next_code = next(starts, len(self.rom))
                        else:
                            stop = min(next_code, end)
                            start = len(chunks)
                            chunks.extend(self.rom[p:stop])
                            print(f'incbin "unclassified.bin":${start:X}..${len(chunks):X}', file=out)
                            p = stop
        (folder / "unclassified.bin").write_bytes(chunks)


def build(game, source):
    rom = Path("build", source).read_bytes()
    folder = Path("build/collection", game)
    folder.mkdir(parents=True, exist_ok=True)
    t = trace(rom)
    HiEmitter(rom, t).write(folder)
    (folder / "issues.txt").write_text("\n".join(sorted(t.issues)))
    print(game, len(t.insns), "instructions,", len(t.owner), "decoded bytes,",
          len(t.issues), "issues", flush=True)
    output = folder / "rebuilt.sfc"
    output.write_bytes(b"")
    run([str(Path("tools/bin/asar").resolve()), "--no-title-check", "--fix-checksum=off",
         "main.asm", output.name], check=True, cwd=folder)
    if output.read_bytes() != rom:
        raise ValueError(f"{game}: assembly changed ROM bytes")
    print(game, "verified byte-for-byte")


if __name__ == "__main__":
    for game, source in GAMES.items():
        build(game, source)
