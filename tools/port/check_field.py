from hashlib import sha256
from itertools import product
from struct import pack, unpack_from

from tools.port.compile_field import BUILD, map_sectors
from tools.port.menu_probe import MENU_CART, PROBE_CART
from tools.port.reset_contracts import verified_images
from tools.port.routine_probe import Cartridge, ProbeError, RAM, Thumb, comparison_report, source_calls


def check_direction(game: str, links: tuple[Thumb, ...]) -> int:
    count = 0
    with source_calls(game, 0xc0404f, "RTL") as (ram, invoke):
        for mask, pending in product(range(16), (0, 1, 0x0100, 0xffff)):
            ram[0x5d9a:0x5d9c] = pack("<H", pending)
            snes = sum(bit for i, bit in enumerate((0x100, 0x200, 0x800, 0x400))
                       if mask & (1 << i))
            for extra in (0, 0xf0ff):
                ram[0x65:0x67] = pack("<H", snes | extra)
                source = invoke(0)
                pad = mask << 4 | (0xff0f if extra else 0)
                for cart in links:
                    actual = cart.call("eb_field_direction", pad, pending)
                    if source["m8"] or actual != source["a"]:
                        raise ProbeError(f"{game} {cart.digest} $C0:404F pad {pad:#x} pending {pending:#x}: "
                                         f"expected {source}, got {actual}")
                    if not pending and cart.call("eb_walk_direction", pad) != actual:
                        raise ProbeError(f"{game} {cart.digest}: wrong normal walk binding {pad:#x}")
                count += 1
    return count


def check_surface(game: str, links: tuple[Thumb, ...]) -> int:
    ring = bytes((i*37 + (i >> 6)*11) & 255 for i in range(4096))
    sentinel = bytes.fromhex("a1 7e 33 79")
    contact = RAM+4096
    with source_calls(game, 0xc054c9, "RTS") as (ram, invoke):
        ram[0xe000:0xf000] = ring
        for cart in links:
            cart.cpu.mem_write(RAM, ring)
        for i in range(4096):
            column, row = 960 + i % 64, 1216 + i//64
            ram[0x5da8:0x5dac] = sentinel
            source = invoke(column, row)
            expected = bytes(ram[0x5da8:0x5dac])
            for cart in links:
                cart.cpu.mem_write(contact, sentinel)
                actual = cart.call("eb_field_surface", RAM, column, row, contact)
                output = bytes(cart.cpu.mem_read(contact, 4))
                if source["m8"] or actual != source["a"] or output != expected:
                    raise ProbeError(f"{game} {cart.digest} $C0:54C9 at {column},{row}: "
                                     f"expected {source['a']}/{expected.hex()}, got {actual}/{output.hex()}")
        if ram[0xe000:0xf000] != ring or any(c.cpu.mem_read(RAM, 4096) != ring for c in links):
            raise ProbeError(f"{game}: modified collision ring")
    return len(ring)


def check_objects(game: str, image: bytes, links: tuple[Thumb, ...]) -> tuple[int, int, int]:
    hits = misses = doors = 0
    with source_calls(game, 0xc07477, "RTL") as (ram, invoke):
        for sector in range(1280):
            pointer = int.from_bytes(image[0x100000+4*sector:0x100003+4*sector], "little")
            base = pointer & 0x3fffff
            count = int.from_bytes(image[base:base+2], "little")
            probes = {(image[p+1], image[p]) for p in range(base+2, base+2+5*count, 5)}
            probes.update(((0, 0), (31, 31)))
            if len(probes) < 1024:
                probes.add(next((i % 32, i//32) for i in range(1024) if (i % 32, i//32) not in probes))
            for x, y in sorted(probes):
                column = (sector % 32)*32 + x
                row = (sector//32)*32 + y
                ram[0x5dbc:0x5dc0] = b"\xcc"*4
                source = invoke(column, row)
                kind = source["a"] & 255
                arg, stored = unpack_from("<HH", ram, 0x5dbc)
                if not source["m8"] or (kind == 255 and (arg, stored) != (0xcccc, 0xcccc)):
                    raise ProbeError(f"{game}: wrong map return contract {source}")
                if kind == 255:
                    expected = 0xffffffff
                    misses += 1
                else:
                    if kind != stored:
                        raise ProbeError(f"{game}: inconsistent object type at {column},{row}")
                    expected = kind << 16 | arg
                    hits += 1
                    doors += kind == 2
                for cart in links:
                    address = cart.symbols[game+"_objects"]
                    actual = cart.call("eb_map_object", address, column, row)
                    if actual != expected:
                        raise ProbeError(f"{game} {cart.digest} $C0:7477 at {column},{row}: "
                                         f"expected {expected:#x}, got {actual:#x}")
    return hits, misses, doors


QUEUE_GUARD = b"\x3c\xa5"*4


def queue_snapshot(ram):
    records = [unpack_from("<HI", ram, 0x5dea+i*6) for i in range(4)]
    return (QUEUE_GUARD + pack("<4I4H", *(s for _, s in records), *(k for k, _ in records))
            + bytes(ram[0x5e02:0x5e06]) + bytes(ram[0x5dc0:0x5dc2])
            + bytes(ram[0x5d9a:0x5d9c]) + QUEUE_GUARD)


def queue_inputs(ram, scripts, enqueue):
    for (i, script), slot, suppress in product(enumerate(scripts), range(4),
                                               (False, True) if enqueue else (False,)):
        kind = (0, 2, 8, 0xffff)[(i+slot) & 3]
        current = kind if suppress else kind ^ 0x8000
        ram[0x5dc0:0x5dc2] = pack("<H", current)
        ram[0x5d9a:0x5d9c] = pack("<H", i & 1)
        for j in range(4):
            offset = 0x5dea+6*j
            ram[offset:offset+6] = pack("<HI", 0x8000+j, 0x12345678+j)
        if enqueue:
            ram[0x1d0e:0x1d12] = pack("<I", script)
            ram[0x5e02:0x5e06] = pack("<HH", i & 3, slot)
        else:
            ram[0x5e02:0x5e06] = pack("<HH", slot, i & 3)
            offset = 0x5dea+6*slot
            ram[offset:offset+6] = pack("<HI", kind, script)
            ram[0x1d06:0x1d0a] = pack("<I", script ^ 0xffffffff)
        yield kind, script


def check_queue(game: str, image: bytes, links: tuple[Thumb, ...]) -> int:
    """Probe all ring indices and this patch's own type-2 event arguments.

    Exercise data transfer, not script execution. Project $7E's interleaved
    six-byte records to the native arrays without sharing compiler logic.
    """
    scripts = {0, 0x80000000, 0xffffffff, 0xf3ffa6 if game == "ebbr" else 0xc5e70b}
    for sector in map_sectors(image):
        for _, _, kind, arg in sector:
            if kind == 2:
                scripts.add(unpack_from("<I", image, 0xf0000+arg)[0])
    count = 0
    for address, symbol in ((0xc064e3, "eb_queue_event"), (0xc06537, "eb_queue_head_kind"),
                            (0xc0654e, "eb_queue_head_script")):
        with source_calls(game, address, "RTL") as (ram, invoke):
            enqueue = address == 0xc064e3
            for kind, script in queue_inputs(ram, sorted(scripts), enqueue):
                initial = queue_snapshot(ram)
                source = invoke(kind)
                if source["m8"]:
                    raise ProbeError(f"{game} ${address:06X}: unexpected M8 return")
                expected = queue_snapshot(ram)
                args = (kind, script) if enqueue else ()
                result = None
                if address == 0xc06537:
                    result = source["a"]
                elif address == 0xc0654e:
                    result = unpack_from("<I", ram, 0x1d06)[0]
                for cart in links:
                    cart.cpu.mem_write(RAM, initial)
                    actual = cart.call(symbol, RAM+len(QUEUE_GUARD), *args)
                    after = bytes(cart.cpu.mem_read(RAM, len(initial)))
                    if after != expected or (result is not None and actual != result):
                        raise ProbeError(f"{game} {cart.digest} ${address:06X} "
                                         f"kind={kind} script={script:#x} initial={initial.hex()} "
                                         f"expected={expected.hex()}/{result} got={after.hex()}/{actual}")
                count += 1
    return count


def check_links(report) -> None:
    links = (Cartridge(MENU_CART, BUILD / "menu-cart.elf"),
             Cartridge(PROBE_CART, BUILD / "menu-probe.elf"))
    report.update(standalone=links[0].digest, probe=links[1].digest)
    for game, image in verified_images():
        result = dict(patch_sha256=sha256(image).hexdigest())
        report["games"][game] = result
        directions = check_direction(game, links)
        surfaces = check_surface(game, links)
        hits, misses, doors = check_objects(game, image, links)
        queue = check_queue(game, image, links)
        result.update(directions=directions, surfaces=surfaces, objects=hits, misses=misses,
                      doors=doors, queue=queue)
        print(f"{game}: both Thumb links match SNES9x on {directions} inputs, {surfaces} cells, "
              f"{hits} objects ({doors} doors), {misses} misses and {queue} queue cases")


if __name__ == "__main__":
    with comparison_report(BUILD / "field-check.json") as results:
        check_links(results)
