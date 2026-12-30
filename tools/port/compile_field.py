from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from

from tools.port.compile_queue import (door_routines, lower_contacts, lower_queue, opening_scripts,
                                      queue_leaves)
from tools.port.native_leaf import Leaf, UnsupportedLeaf, lower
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


def compile_field(folder: Path = BUILD) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    routines = None
    tables = []
    report = {}
    for game, image in verified_images():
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
        scripts = opening_scripts(game, image)
        for name, value in scripts.items():
            tables.append(f"static const uint32_t {game}_{name} = {value}u;\n")
        tables.append(f"const uint16_t {game}_objects[] = {{" + ",".join(map(str, values)) + "};\n")
        report[game] = dict(
            patch_sha256=sha256(image).hexdigest(), sectors=len(sectors),
            table_bytes=2*len(values), opening=scripts,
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
    (folder / "field-build.json").write_text(json.dumps(report, indent=2)+"\n")
    print("Field compiler: movement, queue and door routines plus both sector indexes generated")


if __name__ == "__main__":
    compile_field()
