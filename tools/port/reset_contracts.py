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

    def expect(pc, data):
        if image[pc:pc+len(data)] != data:
            raise ValueError(f"unexpected reset sequence at $C0:{pc:04X}")

    # Mode 1 and no special queue. Check the actual taken path, including
    # the two balanced DP changes and return, before trusting DBR at JSR.
    expect(0x811b, bytes.fromhex("a9 ff ff 8d 02 24"))
    expect(0x812d, bytes.fromhex("a9 01 00 8d 2e 00"))
    expect(0x88b1, bytes.fromhex("e2 20 c2 10 a2 00 00 8e 04 25 8e 06 26 8e 08 27 "
                                 "8e 0a 28 ae 2e 00 ca f0 03"))
    expect(0x88cd, bytes.fromhex("a2 00 05 8e 03 00 a2 00 07 8e 05 00 a2 00 07 "
                                 "8e 07 00 a9 80 8d 0a 00 a9 e0 0b"))
    stores = b"".join(bytes((0x85, y)) for y in range(1, 256, 4))
    for page in (5, 6):
        expect(0x88e7 + (page-5)*132, bytes((0xf4, 0, page, 0x2b)) + stores)
    expect(0x89ef, bytes.fromhex("2b c2 20 6b"))
    expect(0x8b26, bytes.fromhex("c2 30 20 8e 8b"))
    entry(0xc08b8e, "eb_reset_queues")

    # PHP/PLP preserves P. $2402=$FFFF skips all special calls; each
    # CPX is 0 vs 0 (carry set), so no sprite emitter is reached.
    expect(0x8b8e, bytes.fromhex("08 c2 20"))
    for i in range(4):
        pc = 0x8b91 + i*48
        expect(pc, bytes((0xad, 2, 0x24, 0xc9, i, 0, 0xd0, 3)))
        expect(pc+11, bytes.fromhex("a2 00 00 80 1b"))
        expect(pc+43, bytes((0xec, 4+2*i, 0x25+i, 0x90, 0xe0)))
    expect(0x8c51, bytes.fromhex("28 60"))

    # DBR=$7E and capacity=$80 skip the trap and shift loop.
    expect(0x8b2b, bytes.fromhex("e2 20 8b 68 c9 ff d0 02"))
    expect(0x8b35, bytes.fromhex("ad 0a 00 c9 80 f0 04"))
    expect(0x8b40, bytes.fromhex("ae 07 00 9d 00 00 c2 30 ad 2e 00 3a 0a aa"))
    for i in range(8):
        expect(0x8b4e + 6*i, bytes((0xad, 0x31+2*i, 0, 0x9d, 0x41+4*i, 0)))
    expect(0x8b7e, bytes.fromhex("e2 20 ad 2e 00 8d 2c 00 49 03 8d 2e 00 c2 30 6b"))
    expect(0x813d, bytes.fromhex("5c 9a b9 c0"))
    entry(0xc0b99a, "eb_reset_continue")
    expect(0xb99a, bytes.fromhex("c2 31 22 9e 0b ef"))
    entry(0xef0b9e, "eb_reset_bank_ef")

    # HiROM bank EF. Either the marker matches, or the byte fill restores
    # 16/16 before both paths reach the same bank-local JSR.
    marker = image[0x2f0ba7:0x2f0ba9]
    expect(0x2f0b9e, bytes.fromhex("c2 31 0b 7b 69 ec ff 5b a9") + marker +
           bytes.fromhex("8d 77 9f a9 fe 7f 85 06 a9 30 00 85 08 a7 06 c9") + marker +
           bytes.fromhex("f0 15 a9 00 60 85 0e a9 30 00 85 10 a2 00 20 e2 20 a9 00 22 15 8f c0"))
    flags |= 0x20
    entry(0xc08f15, "eb_reset_save_fill")
    expect(0x8f15, bytes.fromhex("e2 20 9b 88 30 04 97 0e 80 f9 c2 30 6b"))
    flags &= ~0x30
    expect(0x2f0bd2, bytes.fromhex("20 83 06"))
    entry(0xef0683, "eb_reset_save_scan")
    # X=0, CPX #6 takes BCC, TXA forwards index 0.
    expect(0x2f0683, bytes.fromhex("c2 31 0b 7b 69 f0 ff 5b a2 00 00 86 0e 80 09 8a 20 30 06"))
    expect(0x2f069b, bytes.fromhex("e0 06 00 90 f2"))
    entry(0xef0630, "eb_save_record_check")
    expect(0x2f0630, bytes.fromhex("c2 31 0b 48 7b 69 e8 ff 5b 68 aa 86 16 a0"))
    expect(0x2f0640, bytes.fromhex("8a 22 32 90 c0"))
    entry(0xc09032, "eb_save_stride_product")
    # Product returns in 16-bit A without a bank change. Follow only
    # already-matching record headers: no repair routine on this path.
    expect(0x9082, bytes.fromhex("ad b0 00 6b"))
    expect(0x2f0645, bytes.fromhex("85 06 64 08 18 a5 06 69 00 60 85 06 a5 08 69 30 00 85 08 "
                                  "a9 91 05 85 0e a9 ef 00 85 10 a5 06 85 12 a5 08 85 14 22 2f 8f c0"))
    entry(0xc08f2f, "eb_save_header_compare")
    expect(0x8f2f, bytes.fromhex("e2 20 a0 ff ff c8 b7 0e f0 06 d7 12 f0 f7 a9 01 c2 30 6b"))
    expect(0x2f066e, bytes.fromhex("c9 00 00 f0 0b"))
    expect(0x2f067e, bytes.fromhex("a9 00 00 2b 60"))
    expect(0x2f0696, bytes.fromhex("a6 0e e8 86 0e e0 06 00 90 f2 2b 60"))
    expect(0x2f0bd5, bytes.fromhex("e2 20 9c 79 9f a2 00 00 86 12 80 0b c2 20 8a 20 25 08 "
                                  "a6 12 e8 86 12 e0 03 00 90 f0"))
    entry(0xef0825, "eb_save_slot_pair")
    # ASL selects record 2*slot; both follow-up paths increment by one.
    expect(0x2f0825, bytes.fromhex("c2 31 0b 48 7b 69 ee ff 5b 68 a8 84 10 98 0a 85 02 20 c0 07"))
    expect(0x2f0843, bytes.fromhex("a6 02 e8 86 0e 8a 20 c0 07"))
    expect(0x2f086f, bytes.fromhex("a4 02 c8 84 10 98 20 c0 07"))
    entry(0xef07c0, "eb_record_integrity")
    expect(0x2f07c0, bytes.fromhex("c2 31 0b 48 7b 69 f0 ff 5b 68 aa 86 0e 8a 20 34 07"))
    entry(0xef0734, "eb_record_sum")
    # Both routines consume the payload following the 32-byte header.
    # EBGSB's partition marker is NOT its payload length.
    stride = image[0x2f063e:0x2f0640]
    payload = int.from_bytes(stride, "little") - 32
    for start in (0x2f0734, 0x2f077b):
        expect(start, bytes.fromhex("c2 31 0b 48 7b 69 f0 ff 5b 68 a0") + stride +
               bytes.fromhex("22 32 90 c0 85 06 64 08 18 a5 06 69 20 60 85 06 a5 08 "
                             "69 30 00 85 08 a2 00 00 8a 85 0e 80"))
    expect(0x2f075f, bytes.fromhex("13 a7 06 29 ff 00 85 02 8a 18 65 02 aa e6 06 a5 0e 1a 85 0e c9")
           + payload.to_bytes(2, "little") + bytes.fromhex("90 e8 8a 2b 60"))
    expect(0x2f07d1, bytes.fromhex("85 04 a6 0e 8a 20 7b 07"))
    entry(0xef077b, "eb_record_xor")
    expect(0x2f07a6, bytes.fromhex("11 a7 06 85 02 8a 45 02 aa e6 06 e6 06 a5 0e 1a 85 0e c9")
           + (payload // 2).to_bytes(2, "little") + bytes.fromhex("90 ea 8a 2b 60"))
    expect(0x2f07d9, bytes.fromhex("85 02 a0") + stride + bytes.fromhex("a6 0e 8a 22 32 90 c0"))
    expect(0x2f07f4, bytes.fromhex("69 1c 60"))
    expect(0x2f0803, bytes.fromhex("69 1e 60"))
    expect(0x2f080f, bytes.fromhex("a7 06 c5 04 d0 06 a7 0a c5 02 f0 05 a9 ff ff 80 03 a9 00 00 2b 60"))
    # Mismatched header or bad payload: clear one record and restore
    # the 20-byte prefix. The terminator is not part of the comparison.
    if image[0x2f0591:0x2f05a6].find(b"\0") != 20:
        raise ValueError("unexpected record prefix length")
    expect(0x2f0673, bytes.fromhex("a6 16 8a 20 a9 05"))
    entry(0xef05a9, "eb_save_blank_record")
    expect(0x2f05a9, bytes.fromhex("c2 31 0b 48 7b 69 e4 ff 5b 68 a0") + stride + bytes.fromhex("22 32 90 c0"))
    expect(0x2f05dd, b"\xa2" + stride + bytes.fromhex("e2 20 a9 00 22 15 8f c0"))
    expect(0x2f05e8, bytes.fromhex("a9 91 05 85 06 a9 ef 00 85 08"))
    expect(0x2f0602, bytes.fromhex("22 22 8f c0"))
    entry(0xc08f22, "eb_save_prefix_length")
    expect(0x8f22, bytes.fromhex("e2 30 a0 ff c8 b7 0e d0 fb c2 30 98 6b"))
    expect(0x2f0628, bytes.fromhex("a5 16 22 ed 8e c0 2b 60"))
    entry(0xc08eed, "eb_save_copy_bytes")
    expect(0x8eed, bytes.fromhex("a8 e2 20 80 04 b7 12 97 0e 88 10 f9 c2 30 6b"))
    # Either invalid record is blanked; A is the destination, X the
    # surviving source. Both JSRs enter after a 16-bit validation return.
    expect(0x2f0839, bytes.fromhex("c9 00 00 f0 31 a5 02 20 a9 05"))
    expect(0x2f084c, bytes.fromhex("c9 00 00 f0 17 a6 0e 8a 20 a9 05"))
    expect(0x2f0868, bytes.fromhex("a6 0e a5 02 20 a2 06"))
    expect(0x2f0878, bytes.fromhex("c9 00 00 f0 0e a4 10 98 20 a9 05 a6 02 a4 10 98 20 a2 06 c2 20 2b 60"))
    entry(0xef06a2, "eb_save_copy_record")
    expect(0x2f06a2, bytes.fromhex("c2 31 0b 48 7b 69 e0 ff 5b 68 85 1e a9 00 60 85 06 a9 30 00 85 08 a0")
           + stride + bytes.fromhex("a5 1e 22 32 90 c0"))
    expect(0x2f06e2, b"\xa0" + stride + bytes.fromhex("8a 22 32 90 c0"))
    expect(0x2f072b, b"\xa9" + stride + bytes.fromhex("22 ed 8e c0 2b 60"))
    expect(0x2f05a6, bytes((1, 2, 4)))
    expect(0x2f0857, bytes.fromhex("a4 10 bb e2 20 bf a6 05 ef 0d 79 9f 8d 79 9f 80 23"))
    expect(0x2f0bf1, bytes.fromhex("c2 20 ad 77 9f 87 06 2b 6b"))


def verified_images():
    lines = (ROOT / "docs/flag-ledger.tsv").read_text().splitlines()
    rows = {line.rsplit("\t", 1)[0] for line in lines if line.endswith(("\tverified", "\tlifted"))}
    for game, filename, crc in (("ebbr", "01 EBBR.sfc", 0x51bc901b),
                                ("ebgsb", "02 EBGSB.sfc", 0xf096a9ad)):
        image = (ROOT / "build" / filename).read_bytes()
        rebuilt = ROOT / "build/collection" / game / "rebuilt.sfc"
        if len(image) != 0x400000 or crc32(image) != crc or image != rebuilt.read_bytes():
            raise ValueError(f"{game}: wrong revision or rebuild mismatch")
        marker, stride = {"ebbr": (0x0530, 0x0550), "ebgsb": (0x0493, 0x0500)}[game]
        if (image[0x2f0ba7:0x2f0ba9] != marker.to_bytes(2, "little") or
                image[0x2f063e:0x2f0640] != stride.to_bytes(2, "little")):
            raise ValueError(f"{game}: unexpected save marker or stride")
        verify(image, rows)
        yield game, image


if __name__ == "__main__":
    for game, image in verified_images():
        print(f"{game}: byte-identical rebuild and reset contracts verified")
