from dataclasses import dataclass
from hashlib import sha256
from struct import pack

from tools.port.native_leaf import UnsupportedLeaf


FIELDS = (
    (0x20, "callback_selector", 2), (0x24, "seed_lo", 2), (0x26, "seed_hi", 2),
    (0x2e, "mode", 2), (0xa1, "field_a1", 2), (0xa3, "field_a3", 2),
    (0x2402, "field_2402", 2), (9, "field_09", 1), (13, "display_shadow", 1),
)
IO_SHA256 = "f884e362a16153ee6aa1ca5fcc9b16af2e96ef44f09623678bd75d2e41e27138"
FIRST_CALL, NESTED_CALL = 0xc08b19, 0xc088b1


@dataclass
class ResetProjection:
    fields: dict
    clears: list
    checkpoints: dict
    instructions: int
    hardware_writes: int

    def emit(self):
        stores = "".join(f"    state->{name} = {self.fields[offset]};\n" for offset, name, _ in FIELDS)
        return "void eb_reset_seed(eb_reset_state_t *state)\n{\n" + stores + "}\n"

    def report(self):
        return dict(scope="cold reset data only", entry="$008141", through="$C08B22",
                    next_call=f"${NESTED_CALL:06X}", instructions=self.instructions,
                    zero_fills=self.clears, hardware_writes=self.hardware_writes,
                    hardware_sha256=IO_SHA256, unit_sha256=sha256(self.emit().encode()).hexdigest())


def project_reset(image, graph):
    if image[0xfffc:0xfffe] != b"\x41\x81" or image[0x8141:0x8147] != bytes.fromhex("18 fb 5c 00 80 c0"):
        raise UnsupportedLeaf("$00:8141: unexpected reset trampoline")
    widths = {offset: width for offset, _, width in FIELDS}
    fields, checkpoints = {}, {}
    clears, hardware = [], []
    pc, instructions = 0xc08000, 3
    a = x = y = s = None
    d = db = cleared = 0
    flags = 0x35
    while instructions < 160:
        ins = graph.insns.get(pc-0xc00000)

        def fail(reason):
            raise UnsupportedLeaf(f"${pc:06X}: reset {reason}")

        if not ins or ins.k != pc >> 16 or (ins.m, ins.x) != (bool(flags & 32), bool(flags & 16)):
            fail("decode or width conflict")
        op, mode, v = ins.mnem, ins.mode, ins.operand
        nxt = pc + ins.size
        instructions += 1
        width = 1 if ins.m else 2
        if op in ("REP", "SEP") and mode == "imm8" and v in (0x20, 0x30):
            flags = flags & ~v if op == "REP" else flags | v
            if flags & 16:
                x = None if x is None else x & 255
                y = None if y is None else y & 255
        elif (op, mode) in (("LDA", "immm"), ("LDX", "immx"), ("LDY", "immx")):
            if op == "LDA":
                if ins.m and a is None:
                    fail("unknown accumulator high byte")
                a = (a & 0xff00) | v if ins.m else v
            elif op == "LDX":
                x = v
            else:
                y = v
            byte = ins.m if op == "LDA" else ins.x
            flags = (flags & ~0x82) | (2 if v == 0 else 0) | (0x80 if v & (128 if byte else 32768) else 0)
        elif (op, mode) == ("TXS", "imp") and x is not None and not ins.x:
            s = x
        elif (op, mode) == ("TCD", "imp") and a is not None:
            d = a
            flags = (flags & ~0x82) | (2 if d == 0 else 0) | (d >> 8 & 0x80)
        elif (op, mode) == ("MVN", "blk"):
            if (ins.m or ins.x or a is None or x is None or y is None or v not in (0, 0x7e7e)
                    or x+1 != y or y != cleared or y+a+1 > (0x2000 if v == 0 else 0x10000)
                    or any(offset <= x < offset+widths[offset] for offset in fields)):
                fail("unproven overlapping zero fill")
            db = v & 255
            clears.append((y, a+1))
            cleared = y+a+1
            x, y, a = cleared-1, cleared & 65535, 65535
        elif op in ("STA", "STZ") and mode in ("abs", "dp"):
            if op == "STA" and a is None:
                fail("unknown store value")
            value = 0 if op == "STZ" else a & (255 if ins.m else 65535)
            bank, offset = (db, v) if mode == "abs" else (0, d+v)
            if bank == 0 and offset >= 0x2000 and width == 1:
                hardware.append(pack("<HB", offset, value))
            elif bank == offset == value == cleared == 0 and width == 1:
                cleared = 1
            elif (bank in (0, 0x7e) and (bank or offset < 0x2000) and offset+width <= cleared
                  and widths.get(offset) == width and offset not in fields):
                fields[offset] = value
            else:
                fail("unbound store")
        elif (op, mode) == ("JSL", "absl"):
            if (s is None or cleared != 0x10000 or not 3 <= s < 0x2000 or db != 0x7e
                    or pc != (0xc08b22 if checkpoints else 0xc08139)
                    or v != (NESTED_CALL if checkpoints else FIRST_CALL)):
                fail("unknown call ABI")
            s -= 3
            checkpoints[v] = dict(a=a, x=x, y=y, s=s, d=d, db=db, p=flags, fields=fields.copy())
            if v == NESTED_CALL:
                break
            nxt = v
        else:
            fail(f"unsupported {op} {mode}")
        pc = nxt
    if (pc != 0xc08b22 or NESTED_CALL not in checkpoints or fields.keys() != widths.keys()
            or clears != [(1, 8191), (8192, 57344)] or d != 0x1f00 or s != 0x1ff9):
        raise UnsupportedLeaf(f"${pc:06X}: incomplete reset projection")
    if sha256(b"".join(hardware)).hexdigest() != IO_SHA256:
        raise UnsupportedLeaf("$C0:8000: unrecognized reset hardware writes")
    return ResetProjection(fields, clears, checkpoints, instructions, len(hardware))
