from hashlib import sha256
from itertools import product
from struct import pack, unpack_from

from tools.port.check_destinations import check_destinations
from tools.port.compile_field import BUILD, map_sectors
from tools.port.check_transfers import check_transfers
from tools.port.check_reset_prefix import check_prefix
from tools.port.earthbound_profile import analyze
from tools.port.native_transfer import discover_transfers, save_bindings
from tools.port.native_reset import project_reset
from tools.port.menu_probe import MENU_CART, PROBE_CART
from tools.port.reset_contracts import ROOT, verified_images
from tools.port.routine_probe import PROBE_D, Cartridge, ProbeError, RAM, Thumb, comparison_report, source_calls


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


DOOR_WORDS = (0x0a34, 0x98a5, 0x4dba, 0x5d60, 0x5dc2, 0x5d58)


def door_snapshot(ram):
    # Contact words 24..29 follow the native input/latch words.
    return (queue_snapshot(ram) + b"".join(bytes(ram[p:p+2]) for p in DOOR_WORDS)
            + bytes(ram[0x119a:0x11a6]) + QUEUE_GUARD)


def door_result(cart, offset, initial):
    cart.cpu.mem_write(RAM, initial)
    cart.call("eb_interact_door", RAM+len(QUEUE_GUARD), RAM+32+2*len(QUEUE_GUARD), offset)
    return bytes(cart.cpu.mem_read(RAM, len(initial)))


def filter_result(cart, initial):
    cart.cpu.mem_write(RAM, initial)
    cart.call("eb_queue_filter", RAM+len(QUEUE_GUARD))
    return bytes(cart.cpu.mem_read(RAM, len(initial)))


def check_doors(game, image, links):
    offsets = {arg for sector in map_sectors(image) for _, _, kind, arg in sector if kind == 2}
    if not offsets:
        raise ProbeError(f"{game}: missing door records")
    # Every distinct offset on the clear path, then independent gate
    # combinations, sign-bit aliases, suppression and a nonempty queue.
    cases = [(arg, 1, 0, 0, 0, 0, 0xffff) for arg in sorted(offsets)]
    cases.extend(product((0, min(offsets) | 0x8000, 0xffff), (0, 0x100), (0, 2, 0x102),
                         (0, 0x100), (0, 0x100), (0, 0x8000), (2, 8)))
    with source_calls(game, 0xc06aca, "RTS") as (ram, invoke):
        for i, (arg, enabled, mode, lock_a, lock_b, pending, current) in enumerate(cases):
            for p, value in zip(DOOR_WORDS, (enabled, mode, lock_a, lock_b, 0xabcd, i & 1)):
                ram[p:p+2] = pack("<H", value)
            ram[0x119a:0x11a6] = pack("<6H", 0xffff, 0x8000, 0x7fff, 0x1234, 0xabcd, 0x8080)
            ram[0x5dea:0x5e02] = bytes(range(24))
            ram[0x5e02:0x5e06] = pack("<HH", (i >> 2) & 3, i & 3)
            ram[0x5dc0:0x5dc2] = pack("<H", current)
            ram[0x5d9a:0x5d9c] = pack("<H", pending)
            initial = door_snapshot(ram)
            source = invoke(arg)
            expected = door_snapshot(ram)
            for cart in links:
                actual = door_result(cart, arg, initial)
                if source["m8"] or actual != expected:
                    raise ProbeError(f"{game} {cart.digest} $C0:6ACA offset={arg:#x} "
                                     f"initial={initial.hex()} expected={expected.hex()} got={actual.hex()}")
    return len(cases)


def check_filter(game, links):
    count = 0
    # 0 = discarded, 1 = retained, 2 = retained zero terminator.
    with source_calls(game, 0xc06b3d, "RTL") as (ram, invoke):
        for read, length, current, pending in product(range(4), range(4), (2, 10), (0, 1)):
            for choices in product(range(3), repeat=length):
                ram[0x5dea:0x5e02] = bytes(range(24))
                for index, choice in enumerate(choices):
                    p = 0x5dea + 6*((read+index) & 3)
                    ram[p:p+6] = pack("<HI", 10 if choice else 8, 0 if choice == 2 else 0x10000 << index)
                ram[0x5e02:0x5e06] = pack("<HH", read, (read+length) & 3)
                ram[0x5dc0:0x5dc2] = pack("<H", current)
                ram[0x5d9a:0x5d9c] = pack("<H", pending)
                initial = queue_snapshot(ram)
                source = invoke(0)
                expected = queue_snapshot(ram)
                for cart in links:
                    actual = filter_result(cart, initial)
                    if source["m8"] or actual != expected:
                        raise ProbeError(f"{game} {cart.digest} $C0:6B3D initial={initial.hex()} "
                                         f"expected={expected.hex()} got={actual.hex()}")
                count += 1
    return count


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


def check_reset(game: str, links: tuple[Thumb, ...]) -> int:
    count = 0
    with source_calls(game, 0xc064d4, "RTL") as (ram, invoke):
        for read, write, pending in product(range(4), range(4), (0, 1, 0x8000, 0xffff)):
            ram[0x5dea:0x5e02] = bytes(range(1, 25))
            ram[0x5e02:0x5e06] = pack("<HH", read, write)
            ram[0x5dc0:0x5dc2] = pack("<H", (read << 8) | write)
            ram[0x5d9a:0x5d9c] = pack("<H", pending)
            initial = queue_snapshot(ram)
            source = invoke(0)
            expected = queue_snapshot(ram)
            for cart in links:
                cart.cpu.mem_write(RAM, initial)
                cart.call("eb_queue_reset", RAM+len(QUEUE_GUARD))
                actual = cart.cpu.mem_read(RAM, len(initial))
                if source["m8"] or actual != expected:
                    raise ProbeError(f"{game} {cart.digest} $C0:64D4 initial={initial.hex()} "
                                     f"expected={expected.hex()} got={actual.hex()}")
            count += 1
    return count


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


def check_growth(game, image, links):
    """Check the four-argument specialization against source JSR results.

    Carry the RNG across calls; prime only the caller's two argument bytes.
    Scratch and flags are covered in the independent full ABI probes.
    """
    guard = b"\x5a\xa5"*4
    weights = image[0x3f2b1:0x3f2b5]
    rates = image[0x15ea70:0x15ea77]
    seeds = (0, 0x56781234, 0xffffffff)
    count = 0
    with source_calls(game, 0xc1d08b, "RTS") as (ram, invoke):
        for seed in seeds:
            ram[0x24:0x28] = pack("<I", seed)
            initial = guard+pack("<I", seed)+guard+weights+guard
            party, table = RAM+len(guard), RAM+2*len(guard)+4
            for cart in links:
                cart.cpu.mem_write(RAM, initial)
                for invalid in (0, 27, 65535):
                    if (cart.call("eb_stat_growth", party, invalid, 0x0201, table) != 65535
                            or bytes(cart.cpu.mem_read(RAM, len(initial))) != initial):
                        raise ProbeError(f"{game} {cart.digest}: invalid level {invalid} changed growth")
            for level, rate in product(range(1, 27), rates):
                zero = 2 + (level*rate)//10
                for current in (2, zero-1, zero, zero+1, 255):
                    packed = rate | (current << 8)
                    ram[PROBE_D+14:PROBE_D+16] = pack("<H", packed)
                    source = invoke(level, 0x9876, 0x4321)
                    expected = source["a"], guard+bytes(ram[0x24:0x28])+guard+weights+guard
                    for cart in links:
                        result = cart.call("eb_stat_growth", party, level, packed, table)
                        actual = result, bytes(cart.cpu.mem_read(RAM, len(initial)))
                        if source["m8"] or actual != expected:
                            raise ProbeError(f"{game} {cart.digest} $C1:D08B seed={seed:#x} step={count} "
                                             f"level={level} rate={rate} current={current}: "
                                             f"expected {expected}, got {actual}")
                    count += 1
    if count != 2730 or not links:
        raise ProbeError(f"{game}: incomplete stat growth comparisons")
    return count


def check_party(game, image, links):
    """Check the specialized native ABI, including state carried across calls."""
    edges = (0, 1, 2, 3, 0xff, 0x100, 0x7fff, 0x8000, 0xfffe, 0xffff)
    guard = b"\xa5\x5a"*4
    count = 0
    for address, name in ((0xc08e9a, "eb_random_draw"), (0xc45f7b, "eb_bounded_roll")):
        with source_calls(game, address, "RTL", set_flags=True) as (ram, invoke):
            for first, second in product(edges, repeat=2):
                seed = pack("<HH", first, second)
                ram[0x24:0x28] = seed
                for cart in links:
                    cart.cpu.mem_write(RAM, guard+seed+guard)
                for i, maximum in enumerate(edges):
                    flags = (i & 3) | ((i & 12) << 4)
                    regs = invoke(maximum, first, second, flags)
                    expected = regs["a"], guard+bytes(ram[0x24:0x28])+guard
                    for cart in links:
                        value = cart.call(name, RAM+len(guard), maximum)
                        actual = value, bytes(cart.cpu.mem_read(RAM, len(expected[1])))
                        if actual != expected:
                            raise ProbeError(f"{game} {cart.digest} ${address:06X} seed={seed.hex()} "
                                             f"step={i} max={maximum}: expected {expected}, got {actual}")
                    count += 1
    if count != 2000 or not links:
        raise ProbeError(f"{game}: incomplete party comparisons")
    return count+check_growth(game, image, links)


def check_links(report) -> None:
    links = (Cartridge(MENU_CART, BUILD / "menu-cart.elf"),
             Cartridge(PROBE_CART, BUILD / "menu-probe.elf"))
    report.update(standalone=links[0].digest, probe=links[1].digest)
    for game, image in verified_images():
        result = dict(patch_sha256=sha256(image).hexdigest())
        report["games"][game] = result
        graph = analyze(image)
        result["reset_projection"] = check_prefix(game, ROOT / "build/collection" / game / "rebuilt.sfc",
                                                  project_reset(image, graph), links)
        transfers = discover_transfers(image, graph)
        save_bindings(transfers)
        result["transfers"] = check_transfers(game, image, transfers, links)
        directions = check_direction(game, links)
        surfaces = check_surface(game, links)
        hits, misses, doors = check_objects(game, image, links)
        resets = check_reset(game, links)
        queue = check_queue(game, image, links)
        interactions = check_doors(game, image, links)
        destinations, gates = check_destinations(game, image, links)
        party = check_party(game, image, links)
        filters = check_filter(game, links)
        result.update(directions=directions, surfaces=surfaces, objects=hits, misses=misses,
                      doors=doors, resets=resets, queue=queue, interactions=interactions, filters=filters,
                      destinations=destinations, gate_cases=gates, party=party)
        print(f"{game}: both Thumb links match SNES9x on {directions} inputs, {surfaces} cells, "
              f"{hits} objects ({doors} doors), {misses} misses, {queue} queue cases, "
              f"{resets} resets, {interactions} interactions, {filters} queue filters, "
              f"{destinations} destinations, {gates} post-script gate cases and {party} party calls")


if __name__ == "__main__":
    with comparison_report(BUILD / "field-check.json") as results:
        check_links(results)
