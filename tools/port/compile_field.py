from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from

from tools.port.compile_queue import (door_routines, lower_contacts, lower_queue, opening_scripts,
                                      queue_leaves)
from tools.port.earthbound_profile import analyze
from tools.port.native_calls import CallGraph
from tools.port.native_leaf import Leaf, UnsupportedLeaf, lower
from tools.port.native_reset import project_reset
from tools.port.native_transfer import discover_transfers, save_bindings, save_mirror
from tools.port.reset_contracts import ROOT, verified_images


SECTORS = 32 * 40
BUILD = ROOT / "build/native"


def field_leaves(image: bytes) -> tuple[Leaf, ...]:
    direction = Leaf(
        0xc0404f, 0xc04116, "uint16_t eb_field_direction(uint16_t keys, uint16_t pending)",
        {"a": "0"},
        {0x5d9a: "pending", 0xc3e12c: str(unpack_from("<H", image, 0x3e12c)[0]),
         0x65: "((keys & 0x30u) << 4) | ((keys & 0x40u) << 5) | ((keys & 0x80u) << 3)"},
        {}, {}, "RTL")
    surface = Leaf(
        0xc054c9, 0xc05503,
        "uint16_t eb_field_surface(const uint8_t *ring, uint16_t column, "
        "uint16_t row, uint16_t *object)",
        {"a": "column", "x": "row"}, {},
        {0x5da8: "if (object) object[0] = {value};",
         0x5daa: "if (object) object[1] = {value};"},
        {0xe000: ("ring", 4096)}, "RTS")
    reset = Leaf(
        0xc064d4, 0xc064e3, "void eb_queue_reset(eb_event_queue_t *queue)",
        {}, {}, {0x5e04: "queue->write = {value};", 0x5e02: "queue->read = {value};",
                 0x5dc0: "queue->current = {value};"}, {}, "RTL",
        returns_a=False, frameless=True)
    return direction, surface, reset


def map_sectors(image: bytes) -> list[list[tuple[int, int, int, int]]]:
    if len(image) != 0x400000:
        raise UnsupportedLeaf("expected a complete 4 MiB HiROM")
    sectors = []
    for index, pointer in enumerate(unpack_from(f"<{SECTORS}I", image, 0x100000)):
        if not (0xc00000 <= pointer <= 0xffffff or 0x8000 <= pointer <= 0xffff):
            raise UnsupportedLeaf(f"sector {index}: unmapped pointer ${pointer:08X}")
        base = pointer & 0x3fffff
        if (base & 65535) == 65535:
            raise UnsupportedLeaf(f"sector {index}: split count")
        count, = unpack_from("<H", image, base)
        if (base & 65535)+2+5*count > 65536:
            raise UnsupportedLeaf(f"sector {index}: records cross bank")
        entries = []
        for i in range(count):
            y, x, kind, arg = unpack_from("<BBBH", image, base+2+5*i)
            if x >= 32 or y >= 32 or kind > 7:
                raise UnsupportedLeaf(f"sector {index}, record {i}: invalid local object")
            entries.append((x, y, kind, arg))
        sectors.append(entries)
    return sectors


def pack_sectors(sectors: list[list[tuple[int, int, int, int]]]) -> list[int]:
    offsets, data = [SECTORS+1], []
    for entries in sectors:
        for x, y, kind, arg in entries:
            data.extend((x | y << 5 | kind << 10, arg))
        offsets.append(SECTORS+1+len(data))
    if len(offsets) != SECTORS+1 or offsets[-1] > 65535:
        raise UnsupportedLeaf("invalid map extent or index overflow")
    return offsets+data


def door_records(image, sectors):
    """Fold the type-2 references and $C0:6CFC arrival calculation per patch."""
    if len(image) != 0x400000:
        raise UnsupportedLeaf("incomplete door image")
    directions = unpack_from("<4H", image, 0x3e1d8)
    if sorted(directions) != [0, 2, 4, 6]:
        raise UnsupportedLeaf("invalid $C3:E1D8 door facing table")
    offsets = sorted({arg & 0x7fff for sector in sectors for _, _, kind, arg in sector if kind == 2})
    records = []
    for offset in offsets:
        script, gate, row, column, style = unpack_from("<IHHHB", image, 0xf0000+offset)
        if script and not 0xc00000 <= script <= 0xffffff:
            raise UnsupportedLeaf(f"$CF:{offset:04X}: invalid door script ${script:08X}")
        if gate == 0x8000 or column >= 1024 or (row & 0x3fff) >= 1280:
            raise UnsupportedLeaf(f"$CF:{offset:04X}: invalid door gate or coordinates")
        # M16/X8 for the shift by 14, then M16/X16 for the table index.
        # CMP #2 bypasses the CLC/ADC #8 adjustment only when facing east.
        facing = directions[row >> 14]
        x = column*8 + (0 if facing == 2 else 8)
        y = (row & 0x3fff)*8
        records.append((script, offset, gate, x, y, facing, style))
    if not records:
        raise UnsupportedLeaf("missing type-2 door records")
    return records


def pack_doors(records):
    effects = {}
    index = []
    for script, offset, gate, x, y, facing, style in records:
        key = script, gate, facing, style
        effect = effects.setdefault(key, len(effects))
        if effect >= 1024 or (x | y) & 7 or not (0 <= x < 16384 and 0 <= y < 16384):
            raise UnsupportedLeaf(f"$CF:{offset:04X}: unrepresentable door")
        # The two 11-bit tile coordinates leave five bits each for a
        # shared effect index. Three aligned halfwords per lookup key.
        index.append((offset, (x >> 3) | ((effect & 31) << 11), (y >> 3) | ((effect >> 5) << 11)))
    return index, list(effects)


def party_header(image, routines):
    """Specialize the generated stat-growth graph to the native party ABI.

    Both RNG words persist. Arithmetic scratch, including the multiply
    counter, is dead outside this native party projection. The source
    caller packs rate/current at D+$0E. No caller D or CPU flags escape.
    """
    expected = {
        0xc08e9a: (0x24, 0x26),
        0xc0915b: (0xb0, 0xb2),
        0xc09231: (0xb0, 0xb2),
        0xc45f7b: (0x24, 0x26, 0xb0, 0xb2),
        0xc09032: (0xb0, 0xb2, 0xb4, 0xb6, 0xc4),
        0xc0914b: (0xb0, 0xb2),
        0xc091f4: (0xb0, 0xb2, 0xb4),
        0xc1d08b: (0x24, 0x26, 0xb0, 0xb2, 0xb4, 0xb6, 0xc4),
    }
    parts = []
    for pc, slots in expected.items():
        leaf, code, actual = routines[f"leaf_{pc:06x}"]
        if (actual != slots or set(leaf.callees)-expected.keys()
                or leaf.dp_args != ((14,) if pc == 0xc1d08b else ())):
            raise UnsupportedLeaf(f"${pc:06X}: changed party ABI")
        if pc == 0xc1d08b:
            # The single-image probe accepts arbitrary signed level inputs.
            # The game only supplies positive levels 1..26 and four weights.
            # Keep the source index calculation and check its bound before
            # reading the converted table instead of linking a whole bank.
            signature = leaf.signature[:-1]+", const uint8_t *weights)"
            code = lower(image, replace(leaf, signature=signature,
                                        byte_arrays={0xc3f2b1: ("weights", 4)}))
            if "weights[x]" not in code or "static const uint8_t rom_" in code:
                raise UnsupportedLeaf("growth table binding changed")
        parts.append("static inline __attribute__((always_inline)) "+code)
    parts.append("""
uint16_t eb_random_draw(eb_party_t *p)
{
    uint16_t io[5];
    io[0] = io[2] = 0;
    io[3] = p->random;
    io[4] = p->auxiliary;
    uint16_t result = leaf_c08e9a(0, 0, 0, io);
    p->random = io[3];
    p->auxiliary = io[4];
    return result;
}

uint16_t eb_bounded_roll(eb_party_t *p, uint16_t maximum)
{
    uint16_t io[7];
    io[0] = 0x1d00;
    io[2] = io[5] = io[6] = 0;
    io[3] = p->random;
    io[4] = p->auxiliary;
    uint16_t result = leaf_c45f7b(maximum, 0, 0, io);
    p->random = io[3];
    p->auxiliary = io[4];
    return result;
}

uint16_t eb_stat_growth(eb_party_t *p, uint16_t level, uint16_t rate_current,
                        const uint8_t *weights)
{
    if (!level || level > 26)
        return UINT16_MAX;
    uint16_t io[11] = {0x1d00, 0, 0, p->random, p->auxiliary, 0, 0, 0, 0, 0, rate_current};
    uint16_t result = leaf_c1d08b(level, 0, 0, io, weights);
    if (result != UINT16_MAX) {
        p->random = io[3];
        p->auxiliary = io[4];
    }
    return result;
}
""")
    return "".join(parts)


def compile_field(folder: Path = BUILD, *, party=None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    routines = None
    transfers = None
    mirror = None
    seed = None
    tables = []
    report = {}
    for game, image in verified_images():
        graph = analyze(image)
        reset = project_reset(image, graph)
        generated_seed = reset.emit()
        if seed is not None and seed != generated_seed:
            raise UnsupportedLeaf(f"{game}: different reset seed binding")
        seed = generated_seed
        generated_transfers = save_bindings(discover_transfers(image, graph))
        if transfers is not None and transfers != generated_transfers:
            raise UnsupportedLeaf(f"{game}: different compiled save transfers")
        transfers = generated_transfers
        generated_mirror = save_mirror(image)
        if mirror is not None and mirror != generated_mirror:
            raise UnsupportedLeaf(f"{game}: different SRAM mirror binding")
        mirror = generated_mirror
        calls = CallGraph(image, graph.insns)
        calls.resolve(0xc1d08b)
        generated_party = party_header(image, {f"leaf_{pc:06x}": row for pc, row in calls.compiled.items()})
        if party is not None and party != generated_party:
            raise UnsupportedLeaf(f"{game}: different compiled party module; split the native binding")
        party = generated_party
        leaves = field_leaves(image)
        code = "".join(lower(image, leaf) for leaf in leaves)
        queue = queue_leaves()
        code += "".join(lower_queue(image, leaf) for leaf in queue)
        clear, door = door_routines()
        code += lower_contacts(image, clear) + lower(image, door)
        if routines is not None and code != routines:
            raise UnsupportedLeaf("field logic diverges between patches; split the native bindings")
        routines = code
        sectors = map_sectors(image)
        values = pack_sectors(sectors)
        doors = door_records(image, sectors)
        index, effects = pack_doors(doors)
        for name, kind, data in (("doors", "eb_door_key_t", index), ("effects", "eb_door_effect_t", effects)):
            rows = ["{"+",".join(map(str, row))+"}" for row in data]
            tables.append(f"static const {kind} {game}_{name}[] = {{" + ",".join(rows) + "};\n")
        scripts = opening_scripts(game, image)
        for name, value in scripts.items():
            if name != "lamp_script":
                tables.append(f"static const uint32_t {game}_{name} = {value}u;\n")
        tables.append(f"const uint16_t {game}_objects[] = {{" + ",".join(map(str, values)) + "};\n")
        report[game] = dict(
            patch_sha256=sha256(image).hexdigest(), sectors=len(sectors),
            reset_projection=reset.report(),
            transfer_sha256=sha256(transfers.encode()).hexdigest(),
            party_sha256=sha256(party.encode()).hexdigest(),
            party_entries=[f"${pc:06X}" for pc in calls.compiled],
            table_bytes=2*len(values), opening=scripts,
            destinations=len(doors), gated=sum(bool(row[2]) for row in doors),
            door_effects=len(effects), door_bytes=6*len(index)+8*len(effects),
            scripted=sum(bool(row[0]) for row in doors), styles=Counter(row[-1] for row in doors),
            records=Counter(k for entries in sectors for _, _, k, _ in entries),
            routines=[dict(entry=f"${leaf.start:06X}", end_exclusive=f"${leaf.end:06X}",
                           signature=leaf.signature) for leaf in leaves+queue+(clear, door)])
    if routines is None or set(report) != {"ebbr", "ebgsb"}:
        raise UnsupportedLeaf("both patches required")
    generated = routines+"".join(tables)
    header = folder / "eb_field.h"
    temp = header.with_suffix(".h.tmp")
    temp.write_text(generated)
    temp.replace(header)
    temp.write_text(party)
    temp.replace(folder / "eb_party_aot.h")
    temp.write_text(transfers)
    temp.replace(folder / "eb_transfer_aot.h")
    temp.write_text(mirror)
    temp.replace(folder / "eb_save_mirror.h")
    temp.write_text(seed)
    temp.replace(folder / "eb_reset_aot.h")
    (folder / "field-build.json").write_text(json.dumps(report, indent=2)+"\n")
    print("Field compiler: movement, queue and door routines plus both sector indexes generated")


if __name__ == "__main__":
    compile_field()
