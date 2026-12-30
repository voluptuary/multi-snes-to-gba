"""Fold the field event ring's six-byte record accesses into native fields.

Each transfer must prove its index, stride, base, low/high order and
control flow. No source addresses or CPU state are needed at runtime.
"""
from struct import unpack_from

from tools.port.native_leaf import CallBinding, Leaf, UnsupportedLeaf, decode, frame_setup


def opening_scripts(game, image):
    """Resolve the cold door branches only; reject changes in their effects."""
    def require(pc, expected):
        pos = pc-0xc00000
        if pos < 0 or image[pos:pos+len(expected)] != expected:
            raise UnsupportedLeaf(f"{game} ${pc:06X}: unsupported opening door script")

    def script(offset, gate):
        ptr, flag = unpack_from("<IH", image, 0xf0000+offset)
        if flag != gate:
            raise UnsupportedLeaf(f"{game} $CF:{offset:04X}: unexpected door flag")
        return ptr

    if game == "ebbr":
        entry = script(0xe48, 0x8313)
        # Flag 785 is clear; set 828 and yield to the lamp sequence.
        require(entry, bytes.fromhex("06 11 03 ac a8 f6 00 04 3c 03 1f 03"))
        return {"lamp_script": entry}
    entry = script(0x615, 0)
    if script(0x4da, 0):
        raise UnsupportedLeaf("unexpected return script")
    # 06 jumps to end if flag 209 or 517 is set; 1F 63 queues kind 10.
    require(entry, bytes.fromhex("06 d1 00 2f 99 c9 00 06 05 02 2f 99 c9 00 1f 63"))
    require(0xc9992f, b"\x02")
    require(entry+20, b"\x02")
    target, = unpack_from("<I", image, entry-0xc00000+16)
    require(target, b"\x10")
    require(target+2, bytes.fromhex("04 05 02 1f e1 10 03 1e 06 d5 01 2f 99 c9 00 "
                                    "04 dc 01 04 0b 00 02"))
    return {"light_script": target, "light_wait": image[target-0xc00000+1]}


def door_routines():
    clear = Leaf(0xc07c5b, 0xc07c8a, "void eb_clear_contacts(eb_door_state_t *state)",
                 {}, {}, {}, {}, "RTL", returns_a=False)
    door = Leaf(
        0xc06aca, 0xc06b21,
        "void eb_interact_door(eb_event_queue_t *queue, eb_door_state_t *state, uint16_t offset)",
        {"a": "offset"},
        {0x0a34: "state->enabled", 0x98a5: "state->mode", 0x5d9a: "queue->pending",
         0x4dba: "state->lock_a", 0x5d60: "state->lock_b"},
        {0x5dc2: "state->active = {value};"}, {}, "RTS",
        calls={0xc064e3: CallBinding(("a", "local_14", "local_16"),
                                     "eb_queue_event(queue, {}, {} | ((uint32_t){} << 16));"),
               0xc07c5b: CallBinding((), "eb_clear_contacts(state);")},
        returns_a=False)
    return clear, door


def queue_leaves():
    def routine(start, end, signature):
        return Leaf(start, end, signature, {}, {}, {}, {}, "RTL")

    return (
        routine(0xc064e3, 0xc06537,
                "void eb_queue_event(eb_event_queue_t *queue, uint16_t kind, uint32_t script)"),
        routine(0xc06537, 0xc0654e, "uint16_t eb_queue_head_kind(const eb_event_queue_t *queue)"),
        routine(0xc0654e, 0xc06578, "uint32_t eb_queue_head_script(const eb_event_queue_t *queue)"),
    )


class RecordAccess:
    """Consume decoded operations strictly; never ignore an unbound effect."""
    def __init__(self, image, leaf):
        self.code = iter(decode(image, leaf))
        self.end = leaf.end

    def take(self, op, mode="imp", value=None):
        pc, actual, form, operand = next(self.code, (self.end, "end", "", 0))
        if (actual, form) != (op, mode) or (value is not None and value != operand):
            raise UnsupportedLeaf(f"${pc:06X}: expected {op} {mode} {value}, "
                                  f"got {actual} {form} {operand}")
        return operand

    def branch(self, op, target):
        pc, actual, form, disp = next(self.code, (self.end, "end", "", 0))
        if (actual, form, pc+2+disp) != (op, "rel8", target):
            raise UnsupportedLeaf(f"${pc:06X}: expected {op} to ${target:06X}")

    def member(self, index):
        # The first ASL clears C for all four valid indices, so the
        # carry-consuming ADC and the last ASL give exactly six times i.
        self.take("LDA", "abs", index)
        self.take("STA", "dp", 4)
        self.take("ASL")
        self.take("ADC", "dp", 4)
        self.take("ASL")
        _, op, mode, value = next(self.code, (self.end, "end", "", 0))
        if (op, mode) == ("TAX", "imp"):
            return "kinds"
        if (op, mode) != ("CLC", "imp"):
            raise UnsupportedLeaf(f"expected indexed record, got {op} {mode} {value}")
        self.take("ADC", "immm", 0x5dec)
        self.take("TAY")
        return "scripts"

    def transfer(self, member, store):
        # Queue layout: DBR:$5DEA + 6*i -> kind; +2/+4 -> script.
        # In native memory, kinds and 32-bit script IDs are separate arrays.
        words = (("absx", 0x5dea, 14),) if member == "kinds" else (
            ("absy", 0, 6), ("absy", 2, 8))
        for mode, offset, local in words:
            if store:
                self.take("LDA", "dp", local)
                self.take("STA", mode, offset)
            else:
                self.take("LDA", mode, offset)
                if member == "scripts":
                    self.take("STA", "dp", local)

    def finish(self):
        self.take("PLD")
        if next(self.code, None) is not None:
            raise UnsupportedLeaf("unexpected instructions after event frame")


def lower_queue(image, leaf):
    _, size, saved = frame_setup(image, leaf)
    code = RecordAccess(image, leaf)
    body = []
    if saved and size == 16:
        # A=kind. D+14 and D+16 in the caller supply the entire script ID.
        code.take("STA", "dp", 14)
        for word in (6, 8):
            code.take("LDA", "dp", word+24)
            code.take("STA", "dp", word)
        code.take("LDA", "dp", 14)
        code.take("CMP", "abs", 0x5dc0)
        code.branch("BEQ", leaf.end-2)
        body.extend(("if (kind == queue->current) return;", "uint16_t slot = queue->write & 3;"))
        fields = {"kinds": "kind", "scripts": "script"}
        for _ in range(2):
            member = code.member(0x5e04)
            if member not in fields:
                raise UnsupportedLeaf("duplicate queue member store")
            code.transfer(member, True)
            body.append(f"queue->{member}[slot] = {fields.pop(member)};")
        code.take("LDA", "abs", 0x5e04)
        code.take("INC")
        code.take("AND", "immm", 3)
        code.take("STA", "abs", 0x5e04)
        pending = code.take("LDA", "immm")
        code.take("STA", "abs", 0x5d9a)
        body.extend(("queue->write = (slot + 1) & 3;", f"queue->pending = {pending};"))
    elif not saved and size == 14:
        member = code.member(0x5e02)
        expected = "kinds" if leaf.start == 0xc06537 else "scripts"
        if member != expected:
            raise UnsupportedLeaf("wrong queue return ABI")
        code.transfer(member, False)
        if member == "scripts":
            # D+6/D+8 in the caller, not the high word left in A.
            for word in (6, 8):
                code.take("LDA", "dp", word)
                code.take("STA", "dp", word+size)
        body.append(f"return queue->{member}[queue->read & 3];")
    else:
        raise UnsupportedLeaf(f"${leaf.start:06X}: wrong queue frame")
    code.finish()
    return leaf.signature+"\n{\n"+"".join("    "+line+"\n" for line in body)+"}\n"


def lower_contacts(image, leaf):
    """Recognize a guarded, half-open word mask loop over slots 24..29."""
    if frame_setup(image, leaf) != (8, 16, False):
        raise UnsupportedLeaf("wrong contact frame")
    code = RecordAccess(image, leaf)
    code.take("LDA", "abs", 0x5d58)
    code.branch("BEQ", leaf.end-2)
    first = code.take("LDA", "immm", 24)
    code.take("STA", "dp", 14)
    code.branch("BRA", 0xc07c83)
    code.take("ASL")
    code.take("CLC")
    code.take("ADC", "immm", 0x116a)
    code.take("TAX")
    code.take("LDA", "absx", 0)
    mask = code.take("AND", "immm")
    code.take("STA", "absx", 0)
    code.take("LDA", "dp", 14)
    code.take("INC")
    code.take("STA", "dp", 14)
    stop = code.take("CMP", "immm", 30)
    code.branch("BCC", 0xc07c6f)
    code.finish()
    return (leaf.signature+"\n{\n"
            "    if (!state->contacts_enabled) return;\n"
            f"    for (uint16_t i = 0; i < {stop-first}; ++i)\n"
            f"        state->contacts[i] &= {mask};\n"
            "}\n")
