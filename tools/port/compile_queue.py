"""Fold the field event ring's six-byte record accesses into native fields.

Each transfer must prove its index, stride, base, low/high order and
control flow. No source addresses or CPU state are needed at runtime.
"""
from tools.port.native_leaf import Leaf, UnsupportedLeaf, decode, frame_setup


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
        pc, op, mode, displacement = next(code.code, (leaf.end, "end", "", 0))
        if (op, mode, pc+2+displacement) != ("BEQ", "rel8", leaf.end-2):
            raise UnsupportedLeaf(f"${pc:06X}: event suppression must branch to PLD")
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
