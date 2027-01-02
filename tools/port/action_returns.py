"""Action stack pops and their shared, non-contiguous recycle/stop tails."""
from dataclasses import dataclass
from hashlib import sha256

from tools.disasm.opcodes import OPCODES, operand_size
from tools.port import action_contracts, actor_lists as lists
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan


SHORT, LONG, END, NEXT = 0xc0966f, 0xc096aa, 0xc099c3, 0xc09a0e
FRAGMENTS = {
    SHORT: (22, "dc42a35552f6be8dc2b811e6947e909d3e5bf1f3a539c19c1c0e27ccea8f6d4f"),
    LONG: (25, "a86dc8935c7c7e731ae2b270792c742bf915de310f9fbe2f393f8ff1a985204e"),
    END: (26, "2db419ed3d3687e0fa9e794d5a81e6ef7b25c86f2fea66b48ebb6d9563517d64"),
    NEXT: (12, "36e5470f48bd90e59b7ca7c5b376319906475c622ffe965773fbf8327e844630"),
}
SLOTS = (*lists.SLOTS, PROBE_D+148, PROBE_D+130, PROBE_D+132,
         *range(0x12e6, 0x1372, 2), *range(0x3000, 0x3012, 2))


@dataclass(frozen=True)
class ReturnPlan(Plan):
    entry: int = 0

    def sample(self, n, a, x, inputs):
        w = list(inputs)
        row = n//16
        actor, current = row % 30, row % 70
        other = (current+1) % 70
        w[1], w[2] = 2*actor, 2*current
        w[3] = w[1]
        w[6] = w[1] if n&1 else 2*((actor+1)%30)
        w[7] = (w[2], 2*other, 65535)[n%3]
        w[self.slots.index(0xa62)+actor] = 65535 if n%5==0 else 0
        w[self.slots.index(0xa9e)+actor] = 65535
        head = self.slots.index(0xada)+actor
        link = self.slots.index(0x125a)
        w[head] = w[2]
        w[link+current] = w[link+other] = 65535
        mode = row//70
        if mode == 1:
            w[link+current] = 2*other
        if mode == 2:
            w[head] = 2*other
            w[link+other] = w[2]
        if self.entry in (SHORT, LONG):
            w[self.slots.index(PROBE_D+132)] = 0x3000
            width = 2 if self.entry == SHORT else 3
            w[self.slots.index(0x12e6)+current] = 0 if mode<3 else width+n%(17-width)
        return a, x, tuple(w)

    def invalid(self):
        _, _, good = self.sample(1, 0, 0, [0]*len(self.slots))
        errors = [(PROBE_D+138, 140), (PROBE_D+138, 1), (PROBE_D+136, 60)]
        if self.entry in (SHORT, LONG):
            errors.extend([(0x12e6, 1), (0x12e6, 17)])
        if self.entry == NEXT:
            errors.append((0x125a, 140))
        else:
            # Fail in the stop helper *after* successful recycling.
            errors.append((0xa50, 65535))
        for pos, bad in errors:
            w = list(good)
            w[self.slots.index(pos)] = bad
            yield 0, 0, tuple(w)


def fragment(calls, start):
    length, digest = FRAGMENTS[start]
    pos = start-0xc00000
    if sha256(calls.image[pos:pos+length]).hexdigest() != digest:
        raise UnsupportedLeaf("action return fragment changed")
    pc, code = pos, []
    while pc < pos+length:
        ins = calls.insns.get(pc)
        if (not ins or ins.m or ins.x or calls.image[pc] != ins.op
                or OPCODES[ins.op] != (ins.mnem, ins.mode)
                or operand_size(ins.mode, False, False)+1 != ins.size
                or int.from_bytes(calls.image[pc+1:pc+ins.size], "little") != (ins.operand or 0)):
            raise UnsupportedLeaf("action return decode")
        if ins.mnem in ("JSR", "JMP") and ins.target != ins.operand:
            raise UnsupportedLeaf("action return target")
        if ins.mode == "rel8" and ins.target != pc+2+int.from_bytes(calls.image[pc+1:pc+2], "little", signed=True):
            raise UnsupportedLeaf("action return branch")
        code.append((0xc00000+pc, ins.mnem, ins.mode, ins.operand or 0))
        pc += ins.size
    if pc != pos+length or code[-1][1] != "RTS":
        raise UnsupportedLeaf("action return extent")
    return code


def recognize(calls, address, size, edges):
    action_contracts.dispatch(calls, address)
    if calls.contracts[address] or set(edges) != {lists.REMOVE, lists.RECYCLE}:
        raise UnsupportedLeaf("action return entry or dependencies")
    code = fragment(calls, address) if address != END else []
    tail = fragment(calls, END)
    # The successor path branches past STY and LDY, retaining the successor in Y.
    code.extend(tail[2:] if address == NEXT else tail)
    _, stop, sites = lists.recognize(calls, lists.STOP, 17, (lists.REMOVE,))
    lists.recognize(calls, lists.RECYCLE, 13, (lists.DETACH,))
    code.extend(stop)
    if size != sum(1+operand_size(mode, False, False) for _, _, mode, _ in code):
        raise UnsupportedLeaf("action return fragment inventory")
    cases = 70*16*(4 if address in (SHORT, LONG) else 3)
    plan = ReturnPlan("action_return", SLOTS, False, True, cases, (), entry=address)
    recycle = tuple((pc, 0xc00000+arg) for pc, op, _, arg in tail if op == "JSR")
    if len(recycle) != 1 or recycle[0][1] != lists.RECYCLE:
        raise UnsupportedLeaf("action recycle target")
    return plan, tuple(code), (*recycle, *sites)


def emit(plan, signature, calls):
    # Both helpers use the same list prefix. A legitimate $FFFF return is
    # distinct from an unsupported traversal, even late in the second helper.
    helpers = ""
    for kind in ("recycle_action", "stop_actor"):
        sig = f"static uint16_t {kind}(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        helper = lists.ListPlan(kind, lists.SLOTS, False, True, 0, ())
        helpers += lists.emit(helper, sig, calls).replace("return 65535u;", "{ out[2]=256; return 65535u; }")
    slot = plan.slots.index
    return helpers+signature+f"""
{{
    uint16_t h[{3+len(SLOTS)}];
    for (unsigned i=0; i<{3+len(SLOTS)}; ++i) h[i]=out[i];
    uint16_t *w=h+3, actor=w[1], current=w[2], y=third, a=first, x=second;
    uint16_t *saved=w+{slot(PROBE_D+148)}, flags=h[2]&65u;
    const unsigned width={2 if plan.entry == SHORT else 3 if plan.entry == LONG else 0};
    if (actor>=60 || current>=140 || ((actor|current)&1)) return 65535u;
    if (width!=3) *saved=y;
    x=current;
    if (width) {{
        uint16_t *sp=w+{slot(0x12e6)}+current/2;
        if (*sp) {{
            if (*sp<width || *sp>16 || w[{slot(PROBE_D+132)}]!=0x3000) return 65535u;
            const uint8_t *stack=(const uint8_t*)(w+{slot(0x3000)});
            if (width==3) w[{slot(PROBE_D+130)}]=stack[*sp-1]|(stack[*sp]<<8);
            *sp-=width;
            y=a=stack[*sp]|(stack[*sp+1]<<8);
            goto done;
        }}
        *saved=0;
    }}
    y=current;
    if ({int(plan.entry == NEXT)}) {{
        y=w[{slot(0x125a)}+current/2];
        if (y&32768u) {{ y=*saved; goto done; }}
    }}
    recycle_action(a,actor,y,h);
    if (h[2]&256u) return 65535u;
    w[{slot(0x1372)}+y/2]=65535;
    a=w[{slot(0xada)}+actor/2];
    if (a&32768u) {{
        a=stop_actor(a,actor,y,h);
        if (h[2]&256u) return 65535u;
        x=h[0]; y=h[1]; flags=h[2];
        goto publish;
    }}
    flags=h[2]&65u; x=actor; y=*saved;
done:
    flags|=((y>>8)&128u)|(!y<<1);
publish:
    for (unsigned i=0; i<{len(SLOTS)}; ++i) out[i+3]=w[i];
    out[0]=x; out[1]=y; out[2]=flags;
    return a;
}}
"""
