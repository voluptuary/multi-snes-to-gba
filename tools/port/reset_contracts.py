"""Check cold-reset entry evidence in both local HiROM rebuilds, read-only."""
from zlib import crc32

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port.contracts import ROOT


def verify(image, rows):
    # Hardware reset: E=1 forces M=X=1, both banks zero. CLC/XCE
    # enters native mode with carry set; JML changes only the program bank.
    if image[0xfffc:0xfffe] != b"\x41\x81" or image[0x8141:0x8147] != bytes.fromhex("18 fb 5c 00 80 c0"):
        raise ValueError("unexpected reset vector or native-mode trampoline")
    flags, dbr = 0x30, 0

    def entry(addr, name):
        m, x = (8 if flags & bit else 16 for bit in (0x20, 0x10))
        bank = addr >> 16
        row = f"${bank:02X}:{addr & 0xffff:04X}\t{name}\t{m}\t{x}\t${dbr:02X}\t${bank:02X}"
        if row not in rows:
            raise ValueError(f"missing ledger state: {row}")

    entry(0x008141, "eb_reset_vector")
    entry(0xc08000, "eb_reset_init")
    # Straight line in bank C0. Reject unknown effects and any earlier branch.
    pc = 0x8000
    while pc < 0x8139:
        op, mode = OPCODES[image[pc]]
        size = operand_size(mode, flags & 0x20, flags & 0x10)
        if op == "REP":
            flags &= ~image[pc + 1]
        elif op == "SEP":
            flags |= image[pc + 1]
        elif op == "MVN":
            dbr = image[pc + 1]  # destination bank is encoded first
        elif op not in {"LDA", "LDX", "LDY", "STA", "STZ", "TXS", "TCD"}:
            raise ValueError(f"unreviewed {op} at $C0:{pc:04X}")
        pc += 1 + size
    if pc != 0x8139 or image[pc:pc+4] != bytes.fromhex("22 19 8b c0"):
        raise ValueError("unexpected first JSL")
    entry(0xc08b19, "eb_reset_first_call")
    # SEP #$20; LDA #0; STA $0009; REP #$20; JSL $C088B1.
    # Only M changes, then returns to 16-bit. No DBR or index changes.
    if image[0x8b19:0x8b26] != bytes.fromhex("e2 20 a9 00 8d 09 00 c2 20 22 b1 88 c0"):
        raise ValueError("unexpected reset path to $C0:88B1")
    entry(0xc088b1, "eb_reset_nested_call")


def verified_images():
    lines = (ROOT / "docs/flag-ledger.tsv").read_text().splitlines()
    rows = {line.rsplit("\t", 1)[0] for line in lines if line.endswith(("\tverified", "\tlifted"))}
    for game, filename, crc in (("ebbr", "01 EBBR.sfc", 0x51bc901b),
                                ("ebgsb", "02 EBGSB.sfc", 0xf096a9ad)):
        image = (ROOT / "build" / filename).read_bytes()
        rebuilt = ROOT / "build/collection" / game / "rebuilt.sfc"
        if len(image) != 0x400000 or crc32(image) != crc or image != rebuilt.read_bytes():
            raise ValueError(f"{game}: wrong revision or rebuild mismatch")
        verify(image, rows)
        yield game, image


if __name__ == "__main__":
    for game, image in verified_images():
        print(f"{game}: byte-identical rebuild and four reset contracts verified")
