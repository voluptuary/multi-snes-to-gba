"""Shared scratch and read-only map bindings for the two terrain call trees."""
from dataclasses import dataclass
from hashlib import sha256

from tools.port.native_leaf import UnsupportedLeaf, frame_setup
from tools.port.routine_probe import PROBE_D
from tools.port.window_calls import Plan, emit_window


SURFACE, SCAN, DIAGONAL, MOVE = 0xc054c9, 0xc05769, 0xc05b4e, 0xc05b7b
SIDES = (0xc057e8, 0xc0583c, 0xc05890, 0xc059ef, DIAGONAL)
EDGES = (0xc05503, 0xc0559c, 0xc05639, 0xc056d0)
FACING, BOX, PAIR = 0xc05cd7, 0xc05d8b, 0xc05f33
FIXED_BOX = 0xc03c4b
# Only these exact source bodies have a proven index domain and loop bound.
# SURFACE already has an independent isolated recipe; compile it only as a child.
BODIES = {
    FIXED_BOX: (19, (BOX,), "82dfb573942f88a11ed700104dd2f59aa0443809e34faadf989d20f012c21034"),
    SURFACE: (58, (), "a72de3c9f15c29206c419ae16740c3afa3c13bea22082c93babe30cd91aee6a7"),
    SCAN: (127, (SURFACE,), "b4c828b2b99c016109b04953728047c5b0157bdd2042b98cd1650ed5fc4f477c"),
    0xc057e8: (84, (SCAN,), "c21d0f0bb7033427e22edf4a1c4f8252f793634367358f0994470dc501ab9df4"),
    0xc0583c: (84, (SCAN,), "6900c853a586503eecdebbfdf49d7510bdb77e104ac26c0cf599d14f668c11a9"),
    0xc05890: (351, (SCAN,), "786ce4b44c24cc43f45fe0442fa2526492b75f934440339f82f17236c71894f3"),
    0xc059ef: (351, (SCAN,), "8b2f4278920fe907ea3888e44a6684895810940ea65917bf592ffaf7595c6383"),
    DIAGONAL: (45, (SCAN,), "2546f3f9375f003dc21be29c9b38939fcb3c1867fd27c7250e45f2f17b360524"),
    MOVE: (348, SIDES, "5847833c8e99e1398e4e1a4b30b1d9ed4d65d470435778344fec6db67e92a2f0"),
    0xc05503: (153, (), "e006a64df1fa1ca11dc402379dd69455bf4d10ca451af47714311130ec7ca1d0"),
    0xc0559c: (157, (), "07ae61b85f2f1d4a4f5e29b56b525782b5752d08e67fde335a6ed042acfba7e3"),
    0xc05639: (151, (), "d1615eb810c1cf8eb400162f3b2fdad44e5b12c65abbdb98ce596d8ed9271374"),
    0xc056d0: (153, (), "411ff6b95801e756a8fc29d512f4c655d1f0d6fb739ae8320aa6a274d6b279fe"),
    FACING: (180, EDGES, "c4b5ea68be63e69f4d1d3073d5b217a2b06c4d38a7bdd66691a3bf5f67700f0c"),
    BOX: (92, EDGES, "89184794e4efea8e40c8169d517732214dc88c0f17902828513bd01db0f7fef2"),
    PAIR: (79, EDGES[2:], "11ba395da9a1ca6d35f641945b09f1ef36460f00dfdd408c02c1dd2a47c77639"),
}
ENTRIES = BODIES.keys() - {SURFACE}
ACTORS, SHAPES = 23, 17
MAP = 0xe000
SCRATCH = 82  # movement (22), horizontal (20), six samples (22), surface (18)
WORDS = (*range(PROBE_D-SCRATCH, PROBE_D, 2), PROBE_D+14, *range(0x5d9a, 0x5dba, 2))
SLOTS = (*WORDS, *range(0x2b6e, 0x2b6e+2*ACTORS, 2), *range(MAP, MAP+4098, 2))


@dataclass(frozen=True)
class TerrainPlan(Plan):
    entry: int = 0

    @property
    def mutable(self):
        return len(WORDS)+(2 if self.entry == FIXED_BOX else 0)

    @property
    def preconditions(self):
        if self.entry == FIXED_BOX:
            return "Fixed shape 12 with two bound coordinates."
        if self.entry in EDGES:
            return "X=shape 0..16."
        if self.entry in (FACING, PAIR):
            return ("Y=actor 0..22, selected shape 0..16." +
                    (" D+14=direction 0..7." if self.entry == FACING else ""))
        if self.entry == BOX:
            return "Y=shape 0..16."
        if self.entry in (DIAGONAL, MOVE):
            return ("A" if self.entry == DIAGONAL else "D+14")+"=direction 0..7."
        return "Full word inputs; six map samples selected by the low six mask bits."

    @property
    def columns(self):
        if self.entry in (*EDGES, FACING, PAIR, BOX, FIXED_BOX):
            return tuple((base, 2, 0, 2, SHAPES) for base in
                         (0xc42a1f, 0xc42a41, 0xc42aa7, 0xc42ac9, 0xc42aeb))
        return ((0xc200b9, 2, 0, 2, 6), (0xc200c5, 2, 0, 2, 6), (0xc200d1, 2, 0, 2, 4))

    def entry_guards(self, emit, reject):
        if self.entry in EDGES:
            emit(f"if (second>={SHAPES}u) {reject}")
        if self.entry in (FACING, PAIR):
            emit(f"if (third>={ACTORS}u || data[third]>={SHAPES}u) {reject}")
        if self.entry == BOX:
            emit(f"if (third>={SHAPES}u) {reject}")
        if self.entry in (MOVE, FACING):
            emit(f"if (w[{WORDS.index(PROBE_D+14)}]>=8u) {reject}")

    def indexed_read(self, emit, mode, base, reject):
        if mode == "absx" and base == MAP:
            # The final unaligned M16 load also reads the byte after the map.
            emit(f"if (x>=4096u) {reject}")
            emit(f"j={2*ACTORS}u+x;")
            emit("b=((const uint8_t*)data)[j]|(((const uint8_t*)data)[j+1]<<8);")
            return
        if mode == "absx" and base == 0x2b6e:
            emit(f"if ((x&1u) || x>={2*ACTORS}u) {reject}")
            emit("b=data[x>>1];")
            return
        offset = len(self.slots)-self.mutable
        for addr, _, _, _, rows in self.columns:
            if mode == "abslx" and addr == base:
                emit(f"if ((x&1u) || x>={2*rows}u) {reject}")
                emit(f"b=data[{offset}+(x>>1)];")
                return
            offset += rows
        raise UnsupportedLeaf("unknown terrain column")

    def sample(self, n, a, x, inputs):
        row = n//16
        w = list(inputs)
        w[WORDS.index(PROBE_D+14)] = row % 8
        w[WORDS.index(0x5d9a)] = int(row % 3 == 0)
        w[WORDS.index(0x5db4)] = (0, 1, 2, 65535)[n % 4]
        if self.entry == SCAN:
            a = (a & ~63) | (row % 64)
        if self.entry == DIAGONAL:
            a = row % 8
        if self.entry in EDGES:
            x = row % SHAPES
        if self.entry in (FACING, PAIR):
            w[self.mutable+row % ACTORS] = (row//ACTORS+n) % SHAPES
        if n % 8 in (0, 1):
            # Both uniform extremes, in addition to independent random tiles.
            w[self.mutable+ACTORS:-1] = [65535*(n % 8)]*2048
        return a, x, tuple(w)

    def invalid(self):
        w = [0]*len(self.slots)
        if self.entry in EDGES:
            yield 0, SHAPES, tuple(w)
        if self.entry == DIAGONAL:
            yield 8, 0, tuple(w)
        if self.entry in (MOVE, FACING):
            w[WORDS.index(PROBE_D+14)] = 8
            yield 0, 0, tuple(w)
        if self.entry in (FACING, PAIR):
            w[WORDS.index(PROBE_D+14)] = 0
            w[self.mutable+5] = SHAPES  # guard harness passes Y=5
            yield 0, 0, tuple(w)


def compile_tree(calls, address, size, edges):
    """Specialize each helper by incoming D; never copy the map into a child."""
    cases = 16 * (ACTORS*8 if address in (FACING, PAIR) else
                  SHAPES*4 if address in (*EDGES, BOX) else 128)
    slots = (*WORDS, 0x9877, 0x987b, *SLOTS[len(WORDS):]) if address == FIXED_BOX else SLOTS
    plan = TerrainPlan("terrain", slots, False, False, cases,
                       ((0, 7),) if address == DIAGONAL else (), entry=address)
    plan.constants(calls.image)
    definitions = {}

    def lower(pc, depth, path):
        span, children, digest = BODIES[pc]
        offset = pc-0xc00000
        if pc in path or sha256(calls.image[offset:offset+span]).hexdigest() != digest:
            raise UnsupportedLeaf("recursive or changed terrain routine")
        leaf, code = calls.fragments(pc, span, children)
        if leaf.end != pc+span or leaf.ret != ("RTL" if pc in (MOVE, FACING, BOX, PAIR, FIXED_BOX) else "RTS"):
            raise UnsupportedLeaf("terrain extent or return")
        child_depth = depth+frame_setup(calls.image, leaf)[1]
        if child_depth > SCRATCH:
            raise UnsupportedLeaf("terrain frame depth")
        helpers = {}
        for child in children:
            name = f"terrain_{child:06x}_{child_depth}"
            if name not in definitions:
                _, _, body = lower(child, child_depth, (*path, pc))
                definitions[name] = body.replace(f"rule_{child:06x}", name)
            helpers[child] = name
        _, short, body = emit_window(calls, leaf, code, plan, (), helpers, {}, {},
                                     bool(path), depth, True, shared=True)
        if short:
            raise UnsupportedLeaf("terrain exit width")
        return leaf, code, body

    span, children, _ = BODIES[address]
    if size != span or set(edges) != set(children):
        raise UnsupportedLeaf("terrain dependency inventory")
    leaf, code, body = lower(address, 0, ())
    return leaf, tuple(code), plan, "".join(definitions.values())+body
