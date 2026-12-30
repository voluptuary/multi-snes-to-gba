"""Lower bounded M16/X16 HiROM leaf routines to plain C at build time.

Only explicitly bound inputs, outputs and private direct-page words are
accessible. Branches become C conditionals. No PC or CPU state survives
in the cartridge. A caller consumes the result and stores, never P.
"""
from dataclasses import dataclass

from tools.disasm.opcodes import OPCODES, operand_size


class UnsupportedLeaf(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Leaf:
    start: int
    end: int  # exclusive, including PLD and the return
    signature: str
    inputs: dict[str, str]
    reads: dict[int, str]
    writes: dict[int, str]
    byte_arrays: dict[int, tuple[str, int]]
    ret: str


def decode(image: bytes, leaf: Leaf) -> list[tuple[int, str, str, int]]:
    pc, end = leaf.start, leaf.end
    if not 0xc00000 <= pc < end <= 0x1000000 or pc >> 16 != (end-1) >> 16:
        raise UnsupportedLeaf(f"${pc:06X}: invalid HiROM extent")
    body = image[pc-0xc00000:end-0xc00000]
    if (len(body) != end-pc or len(body) < 12
            or body[:6] != bytes.fromhex("c2 31 0b 48 7b 69")
            or body[6] not in (0xee, 0xf0) or body[7:10] != bytes.fromhex("ff 5b 68")):
        raise UnsupportedLeaf(f"${pc:06X}: unknown frame setup")
    offset = 10
    result = []
    while offset < len(body):
        op, mode = OPCODES[body[offset]]
        size = 1 + operand_size(mode, False, False)
        if offset+size > len(body):
            raise UnsupportedLeaf(f"${pc+offset:06X}: truncated {op}")
        value = int.from_bytes(body[offset+1:offset+size], "little", signed=mode == "rel8")
        result.append((pc+offset, op, mode, value))
        offset += size
    if leaf.ret not in ("RTL", "RTS") or [op for _, op, _, _ in result[-2:]] != ["PLD", leaf.ret]:
        raise UnsupportedLeaf(f"${pc:06X}: wrong return ABI")
    return result[:-1]


def lower(image: bytes, leaf: Leaf) -> str:
    """Build a forward CFG. Intersect initialized locals at every join."""
    code = decode(image, leaf)
    frame_size = 256-image[leaf.start-0xc00000+6]
    targets = set()
    incoming = {code[0][0]: {name: 0 if expr == "0" else 65535
                             for name, expr in leaf.inputs.items()}}
    emitted = []
    locals_used = set(leaf.inputs)
    consumed = set()
    for index, (pc, op, mode, value) in enumerate(code):
        def reject(reason):
            raise UnsupportedLeaf(f"${pc:06X}: {op} {mode}: {reason}")

        if pc not in incoming:
            reject("unreachable or misaligned entry")
        defined = incoming[pc].copy()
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

        def edge(target):
            if target <= pc or target >= leaf.end:
                reject("backward or escaping edge")
            other = incoming.get(target, defined)
            incoming[target] = {k: max(defined[k], other[k]) for k in defined.keys() & other.keys()}

        def dp():
            if value & 1 or value+2 > frame_size:
                reject("overlapping or external DP word")
            return f"local_{value}"

        def operand():
            if mode in ("immm", "immx"):
                return str(value)
            if mode == "dp":
                return read(dp())
            if mode == "abs" and value in leaf.reads:
                return leaf.reads[value]
            if mode == "absx" and value in leaf.byte_arrays:
                # The next AND discards the high byte. Never overread
                # the final byte of an external native array.
                if op != "LDA" or code[index+1][1:] != ("AND", "immm", 255):
                    reject("word load exceeds byte binding")
                name, length = leaf.byte_arrays[value]
                if defined.get("x", 65535) >= length:
                    reject("unproven array index")
                return f"{name}[{read('x')}]"
            if mode == "abslx" and value in leaf.reads:
                if defined.get("x") != 0:
                    reject("unproven constant ROM index")
                return leaf.reads[value]
            reject("unbound read")

        def load(reg, expr, maximum=None):
            assign(reg, expr, maximum)
            assign("zero", f"{reg} == 0")

        match op, mode:
            case ("LDA" | "LDX" | "LDY"), _:
                load(op[-1].lower(), operand())
            case ("STA" | "STX" | "STY"), "dp":
                assign(dp(), read(op[-1].lower()))
            case ("STA" | "STX" | "STY"), "abs" if value in leaf.writes:
                lines.append(leaf.writes[value].format(value=read(op[-1].lower())))
            case ("TXA" | "TAX" | "TAY" | "TYA"), "imp":
                load(op[-1].lower(), read(op[1].lower()))
            case "AND", _:
                rhs = operand()
                load("a", f"{read('a')} & ({rhs})", min(bound("a"), bound(rhs)))
            case "CMP", _:
                rhs = operand()
                assign("zero", f"{read('a')} == {rhs}")
                assign("carry", f"a >= {rhs}")
            case ("ASL" | "LSR"), "imp":
                assign("carry", read("a")+(" >> 15" if op == "ASL" else " & 1"))
                if op == "ASL":
                    load("a", "a << 1", min(65535, bound("a")*2))
                else:
                    load("a", "a >> 1", bound("a")//2)
            case ("CLC" | "SEC"), "imp":
                assign("carry", "0" if op == "CLC" else "1")
            case ("ADC" | "SBC"), _:
                rhs = operand()
                if op == "SBC":
                    rhs = f"(0xffffu ^ ({rhs}))"
                maximum = bound("a")+bound(rhs)+bound("carry")
                assign("sum", f"(uint32_t){read('a')} + ({rhs}) + {read('carry')}")
                assign("carry", "sum >> 16", 1)
                load("a", "(uint16_t)sum", min(65535, maximum))
            case ("BEQ" | "BNE" | "BCC" | "BCS" | "BRA"), "rel8":
                dest = pc+2+value
                target = f"goto L{dest:06x};"
                if op != "BRA":
                    flag = read("zero" if op in ("BEQ", "BNE") else "carry")
                    target = f"if ({'!' if op in ('BNE', 'BCC') else ''}{flag}) {target}"
                lines.append(target)
                edge(dest)
                targets.add(dest)
            case "JMP", "abs":
                dest = (pc & 0xff0000) | value
                lines.append(f"goto L{dest:06x};")
                edge(dest)
                targets.add(dest)
            case "PLD", "imp" if index == len(code)-1:
                lines.append(f"return {read('a')};")
            case _:
                reject("unsupported instruction or flag effect")
        if op not in ("JMP", "BRA", "PLD"):
            edge(code[index+1][0])
        emitted.append((pc, lines))
    if targets - {pc for pc, _ in emitted}:
        raise UnsupportedLeaf(f"${leaf.start:06X}: branch into operand or return")
    out = [leaf.signature, "{"]
    unused_flags = {"carry", "zero"} - consumed
    for name in sorted(locals_used - unused_flags):
        kind = "uint32_t" if name == "sum" else "uint16_t"
        init = " = "+leaf.inputs[name] if name in leaf.inputs else ""
        out.append(f"    {kind} {name}{init};")
    for pc, lines in emitted:
        if pc in targets:
            out.append(f"L{pc:06x}:")
        out.extend("    "+line for line in lines if line.split()[0] not in unused_flags)
    out.append("}")
    return "\n".join(out)+"\n"
