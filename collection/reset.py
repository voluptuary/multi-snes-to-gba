"""python3 -m collection.reset build/*.sfc: list the verified HiROM reset path."""
from pathlib import Path
from sys import argv
from tools.disasm.opcodes import OPCODES, BRANCHES, TERMINATORS, operand_size


def listing(rom):
    pc = int.from_bytes(rom[0xfffc:0xfffe], "little")
    if rom[pc:pc+6] != bytes.fromhex("18 fb 5c 00 80 c0"):
        raise ValueError("Unexpected EarthBound reset stub")
    flags = 0x30
    while True:
        offset = pc & 0x3fffff
        name, mode = OPCODES[rom[offset]]
        length = 1 + operand_size(mode, flags & 32, flags & 16)
        raw = rom[offset:offset+length]
        yield f"{pc:06X}  {raw.hex(' '):12} {name} {mode}\n"
        if pc < 0x10000 and raw[0] == 0x5c:
            pc = int.from_bytes(raw[1:], "little")
            continue
        if name in BRANCHES | TERMINATORS | {"JSR", "JSL", "PLP", "BRK", "COP"}:
            break
        if name == "REP":
            flags &= ~raw[1]
        elif name == "SEP":
            flags |= raw[1]
        pc += length


if __name__ == "__main__":
    for arg in argv[1:]:
        path = Path(arg)
        path.with_suffix(".reset.txt").write_text("".join(listing(path.read_bytes())))
