"""Lower sparse actor constructors with typed actor and action columns."""
from dataclasses import dataclass
from hashlib import sha256

from tools.disasm.opcodes import operand_size
from tools.port import action_contracts, actor_lists
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.window_calls import Plan, emit_window


INIT, CREATE, INDEX, CHANGE = 0xc092f5, 0xc09321, 0xc093f9, 0xc09403
CLAIM, APPEND, REBUILD = 0xc09c02, 0xc09c57, 0xc09cd7
POP, RESET, RELEASE = action_contracts.POP, actor_lists.RESET, actor_lists.RELEASE
NEW = (CLAIM, APPEND, POP, RESET)
ENTRIES = (CLAIM, APPEND, REBUILD, CHANGE, INDEX, CREATE, INIT)
# Only owned instructions count. The two intervening fragments after $C093B7
# and $C093F7 are other entries. The constructor joins CHANGE at $C0941E.
TABLES = {
    INIT: {"73e19eb8bc600156a30599abea7987a3ff16d26e1ba988d3e3a50a19394910a8": 0xf6cbd4,
           "fe072dc1770bf57d6235ac55b224db6fa223e80c2a45ad01383957cd43554fce": 0xc400d4},
    CREATE: {"29d3cd318967d5b7ce0960f6306cc6bcdd0303221d7aaa309ecabf6e6c0cec64": 0xf6cbd4,
             "6f75626e06b07d8309301e702fa8c206b5fb2d95b66bb7c1a19ff1f68cfde64f": 0xc400d4},
}
BODIES = {
    INIT: (272, NEW, TABLES[INIT]), CREATE: (228, NEW, TABLES[CREATE]),
    INDEX: (10, (CHANGE,), ("9a202055204ef3b52a984ca4d907382ab89ed16112097063cd0f4b8bf24e836e",)),
    CHANGE: (57, (RELEASE, POP, RESET), ("2d9cf907704bda56fb24ab0d230ab468c8bd8ed0b2d9b6be5035f48db80ccf4b",)),
    CLAIM: (51, (), ("96e00266a958351a3d0fccc8515528667c3545aa6c88cd794dbec55f5275a420",)),
    APPEND: (28, (), ("c84b0496e8480ae516c9b867b4fe135b0166ae33ba98a3e5ab638cf42f6f7e3e",)),
    REBUILD: (44, (), ("2209c9cfc361ce50e044db42eb1c4795490cb01512d3858a99da0a220b4b99cf",)),
    POP: (15, (), ("455cd5ce8c418e09a57dff11ee45a2740c4dc2207a5d14cb434b5d88678315ec",)),
    **{pc: (length, children, (digest,)) for pc, (_, length, children, digest)
       in actor_lists.ROUTINES.items() if pc in (RESET, RELEASE)},
}
SIZES = {**dict.fromkeys(range(0xa62, 0x125a, 60), 60),
         **dict.fromkeys(range(0x125a, 0x1516, 140), 140)}


@dataclass(frozen=True)
class ActorPlan(Plan):
    entry: int = 0

    @property
    def mutable(self):
        return len(self.slots)

    @property
    def columns(self):
        # Three bytes per script, with a final word read at offset 3*i+2.
        return ((self.table, 770, 0, 770, 1),) if self.table else ()

    def entry_guards(self, emit, reject):
        if self.entry in (CREATE, INIT):
            emit(f"if (first>255u) {reject}")
        if self.entry in (CHANGE, APPEND):
            emit(f"if ((second&1u) || second>=60u) {reject}")
        if self.entry == INDEX:
            emit(f"if (second>=30u) {reject}")
        if self.entry in (INDEX, CHANGE):
            # Inactive actors spin indefinitely in the original.
            idx = "second" if self.entry == INDEX else "(second>>1)"
            emit(f"if (w[{self.slots.index(0xa62)}+{idx}]&32768u) {reject}")

    def operand(self, emit, index, op, mode, val, width, reject):
        if width != 16:
            raise UnsupportedLeaf("actor operand width")
        if mode == "abslx":
            if not self.table or val not in (self.table, self.table+2) or op != "LDA":
                raise UnsupportedLeaf("unknown actor script table")
            emit(f"if (x>765u || x%3u) {reject}")
            emit(f"j=x+{val-self.table}; b=((const uint8_t*)data)[j]|(((const uint8_t*)data)[j+1]<<8);")
            return
        reg = mode[-1]
        if val not in SIZES or val not in index or index.get(val+SIZES[val]-1) != index[val]+SIZES[val]-1:
            raise UnsupportedLeaf("actor column span")
        emit(f"if (({reg}&1u) || {reg}>={SIZES[val]}u) {reject}")
        emit(f"j={reg}+{index[val]}u;")
        if op not in ("STZ", "STA"):
            emit("b=p[j]|(p[j+1]<<8);")

    def sample(self, n, a, x, inputs):
        row = n//16
        actor, action = row%30, row%70
        words = list(inputs)

        def put(pos, value):
            if pos in self.slots:
                words[self.slots.index(pos)] = value

        def chain(base, head, nodes):
            put(head, 2*nodes[0] if nodes else 65535)
            for i, node in enumerate(nodes):
                put(base+2*node, 2*nodes[i+1] if i+1<len(nodes) else 65535)

        others = [(actor+j)%30 for j in range(1, 30)]
        k = (0, 1, 7, 29)[row//30%4]
        if self.entry in (CLAIM, CREATE, INIT):
            a = (row*17+n)%256
            width = 2 if self.entry == CLAIM else 1
            put(0xa4c, width*actor)
            put(0xa4e, width*(actor+1))
            chain(0xa9e, 0xa52, others[:k]+[actor] if n%8 != 1 else [])
            chain(0xa9e, 0xa50, others[k:])
            chain(0x125a, 0xa54, [] if n%8 == 0 else [action, (action+1)%70])
        elif self.entry == APPEND:
            x = actor*2
            chain(0xa9e, 0xa50, others[:k])
        elif self.entry == REBUILD:
            chain(0xa9e, 0xa52, [actor]+others[:k] if n%8 else [])
        elif self.entry in (INDEX, CHANGE):
            x = actor if self.entry == INDEX else 2*actor
            put(0xa62+actor*2, n)
            count = (0, 1, 2, 69)[row//70]
            chain(0x125a, 0xada+actor*2, [(action+i)%70 for i in range(count)])
            chain(0x125a, 0xa54, [(action+count)%70])
        return a, x, tuple(words)

    def invalid(self):
        a, x, good = self.sample(2, 0, 0, [0]*len(self.slots))
        if self.entry in (CREATE, INIT):
            yield 256, x, good
            # Fails in APPEND after both free heads and actor fields changed.
            errors = [(0xa50, 60), (0xa54, 140)]
        elif self.entry in (INDEX, CHANGE):
            yield a, 30 if self.entry == INDEX else 1, good
            errors = [(0xa62, 65535), (0xada, 140), (0xa54, 65535)]
        elif self.entry == APPEND:
            errors = [(0xa50, 1), (0xa50, 60)]
        else:
            errors = [(0xa52, 1), (0xa52, 60)]
        for pos, value in errors:
            words = list(good)
            words[self.slots.index(pos)] = value
            yield a, x, tuple(words)


def compile_tree(calls, address, size, edges, *, private=False):
    length, targets, _ = BODIES[address]
    if size != length or set(edges) != set(targets):
        raise UnsupportedLeaf("actor allocation dependency inventory")
    specs, slots = {}, set()
    table = 0

    def visit(pc, path):
        nonlocal table
        if pc in path:
            raise UnsupportedLeaf("recursive actor allocation")
        if pc in specs:
            return
        length, children, digests = BODIES[pc]
        leaf, code = calls.fragments(pc, length, children)
        expected = "RTL" if pc in (INIT, CREATE, INDEX, CHANGE, REBUILD) else "RTS"
        if not leaf.bare or leaf.ret != expected:
            raise UnsupportedLeaf("actor allocation ABI")
        digest = sha256()
        for ins, op, mode, val in code:
            pos = ins-0xc00000
            digest.update(calls.image[pos:pos+1+operand_size(mode, False, False)])
            if mode in ("absx", "absy"):
                if val not in SIZES:
                    raise UnsupportedLeaf("actor column")
                slots.update(range(val, val+SIZES[val], 2))
            if mode == "abs" and op != "JSR":
                slots.add(val)
        if digest.hexdigest() not in digests:
            raise UnsupportedLeaf("changed actor allocation fragment")
        if pc in TABLES:
            table = TABLES[pc][digest.hexdigest()]
        for child in children:
            visit(child, (*path, pc))
        specs[pc] = leaf, code

    visit(address, ())
    cases = 16*(280 if address in (CHANGE, INDEX) else 120)
    plan = ActorPlan("actor_group", tuple(sorted(slots)), False, True, cases, (), table, address)
    plan.constants(calls.image)
    definitions = []
    for pc, (leaf, code) in specs.items():
        helpers = {child: f"rule_{child:06x}" for child in BODIES[pc][1]}
        _, short, body = emit_window(calls, leaf, code, plan, (), helpers, {}, {},
                                     private or pc != address, 0, True, shared=True)
        if short:
            raise UnsupportedLeaf("actor allocation exit width")
        definitions.append(body)
    leaf, code = specs[address]
    return leaf, tuple(code), plan, "".join(definitions)
