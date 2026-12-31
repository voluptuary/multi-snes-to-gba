"""Exercise original door dispatch blocks without running destination scripts."""
from struct import pack, unpack_from

from tools.port.routine_probe import ProbeError, RAM, source_calls


def referenced_offsets(image):
    offsets = set()
    for sector in range(1280):
        pointer, = unpack_from("<I", image, 0x100000+4*sector)
        base = pointer & 0x3fffff
        count, = unpack_from("<H", image, base)
        for index in range(count):
            kind, arg = unpack_from("<BH", image, base+4+5*index)
            if kind == 2:
                offsets.add(arg & 0x7fff)
    return sorted(offsets)


def source_destinations(game, offsets):
    # D=$1D00. Each independent block returns before any external effect.
    # $6D7B rebuilds A/X/Y from D+2/4 and the row facing bits for $3FA9.
    records = {}
    with source_calls(game, 0xc06c0f, "RTL", block_exits=(0xc06c41, 0xc06c4d)) as (ram, invoke):
        for offset in offsets:
            ram[0x1d0a:0x1d0e] = pack("<I", 0xcf0000+offset)
            invoke(0)
            script, = unpack_from("<I", ram, 0x1d06)
            records[offset] = [script, offset]
    with source_calls(game, 0xc06c6b, "RTL", block_exits=(0xc06c6d,)) as (ram, invoke):
        for offset in offsets:
            ram[0x1d06:0x1d0a] = pack("<I", 0xcf0004+offset)
            records[offset].append(invoke(0)["a"])
    with source_calls(game, 0xc06cfc, "RTL", block_exits=(0xc06d39,)) as (ram, invoke):
        for offset in offsets:
            ram[0x1d0a:0x1d0e] = pack("<I", 0xcf0000+offset)
            invoke(0)
            records[offset].extend(unpack_from("<HH", ram, 0x1d02))
    with source_calls(game, 0xc06d7b, "RTL", block_exits=(0xc06d9b,)) as (ram, invoke):
        for offset in offsets:
            coords = records[offset][3:5]
            ram[0x1d02:0x1d06] = pack("<HH", *coords)
            ram[0x1d0a:0x1d0e] = pack("<I", 0xcf0000+offset)
            regs = invoke(0)
            if regs["m8"] or [regs["a"], regs["x"]] != coords:
                raise ProbeError(f"{game} $CF:{offset:04X}: expected $C0:3FA9 A/X={coords}, got {regs}")
            records[offset].append(regs["y"])
    with source_calls(game, 0xc06cc1, "RTL", block_exits=(0xc06cd9,)) as (ram, invoke):
        for offset in offsets:
            ram[0x1d0a:0x1d0e] = pack("<I", 0xcf0000+offset)
            records[offset].append(invoke(0)["a"])
    return records


def gate_inputs(gate):
    if not gate:
        yield b""
        return
    index = (gate & 0x7fff)-1
    if index < 0:
        raise ProbeError("invalid zero flag ID")
    for fill in (0, 255):
        flags = bytearray([fill])*(index//8+1)
        yield bytes(flags)
        flags[-1] ^= 1 << (index & 7)
        yield bytes(flags)


def seed_flags(game, ram, flags):
    # EBBR $C2:1643 switches bases at byte $80 while retaining X.
    # EBGSB $C2:164A uses a single base for the entire flag vector.
    if game == "ebbr":
        if len(flags) > 0x11d:
            raise ProbeError("EBBR flag exceeds $C2:163B bound")
        ram[0xb600:0xb600+len(flags[128:])] = flags[128:]
        flags = flags[:128]
    ram[0x9c08:0x9c08+len(flags)] = flags


def check_destinations(game, image, links):
    title = {"ebbr": 0, "ebgsb": 1}[game]
    offsets = referenced_offsets(image)
    if len(offsets) != (748, 840)[title] or not links:
        raise ProbeError(f"{game}: incomplete door inputs ({len(offsets)} offsets, {len(links)} links)")
    records = source_destinations(game, offsets)
    cases = 0
    ptr = RAM+0x1800
    guard = b"\x5a\xa5"*4
    initial = guard + bytes([0xcc])*16 + guard
    with source_calls(game, 0xc06c4d, "RTL", block_exits=(0xc06c95, 0xc06e00)) as (ram, invoke):
        for offset, expected in records.items():
            for cart in links:
                for arg in (offset, offset | 0x8000):
                    cart.cpu.mem_write(ptr-len(guard), initial)
                    found = cart.call("eb_door_find", title, arg, ptr)
                    raw = cart.cpu.mem_read(ptr-len(guard), len(initial))
                    actual = list(unpack_from("<I4H2B", raw, len(guard)))
                    if found != 1 or actual != expected or not raw.startswith(guard) or not raw.endswith(guard):
                        raise ProbeError(f"{game} {cart.digest} $CF:{offset:04X} arg={arg:#x}: "
                                         f"expected {expected}, got {actual} found={found} raw={raw.hex()}")
            for flags in gate_inputs(expected[2]):
                ram[0x1d16:0x1d1a] = pack("<I", 0xcf0000+offset)
                ram[0x5dc2:0x5dc4] = pack("<H", 1)
                seed_flags(game, ram, flags)
                invoke(0)
                allowed, = unpack_from("<H", ram, 0x5dc2)
                for cart in links:
                    if flags:
                        cart.cpu.mem_write(RAM, flags)
                    actual = cart.call("eb_door_allowed", ptr, RAM if flags else 0, len(flags))
                    if actual != allowed:
                        raise ProbeError(f"{game} {cart.digest} $C0:6C4D $CF:{offset:04X} flags={flags.hex()}: "
                                         f"expected {allowed}, got {actual}")
                cases += 1
    missing = {a for offset in offsets for a in (offset+1, offset-1) if 0 <= a < 0x8000} - records.keys()
    for cart in links:
        cart.cpu.mem_write(ptr-len(guard), initial)
        for offset in sorted(missing | {0x7fff}):
            if cart.call("eb_door_find", title, offset, ptr):
                raise ProbeError(f"{game} {cart.digest} $CF:{offset:04X}: accepted missing record")
        if (cart.call("eb_door_find", 2, offsets[0], ptr) or cart.call("eb_door_find", title, offsets[0], 0)
                or cart.call("eb_door_allowed", 0, 0, 0)
                or cart.cpu.mem_read(ptr-len(guard), len(initial)) != initial):
            raise ProbeError(f"{game} {cart.digest}: accepted invalid door input")
    return len(records), cases
