"""Compare opening event state at completed fields, independently of pixels."""
from ctypes import c_uint8
from struct import Struct, unpack_from
from subprocess import check_output


# Four script IDs, four kinds, read/write/current/pending, door latch,
# and one title-specific flag. No game RAM dumps or emulator state files.
RECORD = Struct("<4I10H")
FIELDS = ("script0", "script1", "script2", "script3", "kind0", "kind1", "kind2",
          "kind3", "read", "write", "current", "pending", "door_active", "event_flag")
FLAGS = {"ebbr": 828, "ebgsb": 517}


def source_event(game, ram):
    records = [unpack_from("<HI", ram, 0x5dea+6*i) for i in range(4)]
    index = FLAGS[game]-1
    return RECORD.pack(*(script for _, script in records), *(kind for kind, _ in records),
                       *unpack_from("<HH", ram, 0x5e02), unpack_from("<H", ram, 0x5dc0)[0],
                       unpack_from("<H", ram, 0x5d9a)[0], unpack_from("<H", ram, 0x5dc2)[0],
                       (ram[0x9c08+index//8] >> (index & 7)) & 1)


def capture_steps(route, emu, folder):
    """Caller advances the SNES through all watches before the next yield."""
    if folder.name != route.game:
        raise ValueError(f"{route.name}: wrong source title")
    records = bytearray()
    for tick, buttons, keys in route.steps():
        if len(records) != tick*RECORD.size:
            raise ValueError(f"{route.name}: missing or repeated source field {tick}")
        yield tick, buttons, keys
        records.extend(source_event(route.game, emu.wram))
    if not records or len(records) != RECORD.size*sum(count for count, _ in route.segments):
        raise ValueError(f"{route.name}: incomplete event capture")
    (folder / f"{route.name}-events.bin").write_bytes(records)


def event_address(elf):
    for line in check_output(["arm-none-eabi-nm", "-S", elf], text=True).splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[2:] == ["B", "eb_active_field"]:
            addr, size = (int(s, 16) for s in parts[:2])
            if size == 32 and 0x03000000 <= addr <= 0x03007500-size:
                return addr
    raise ValueError(f"{elf}: missing active field layout")


def native_event(game, gba, addr):
    def read(p):
        buf = (c_uint8 * 32)()
        gba.gba_block(p, len(buf), buf)
        return bytes(buf)

    field = read(addr)
    queue, = unpack_from("<I", field)
    if queue & 3 or not 0x03000000 <= queue <= 0x03007fe0:
        raise ValueError(f"{game}: invalid IWRAM event queue ${queue:08X}")
    return read(queue) + field[12:14] + (field[30:32] if game == "ebbr" else field[28:30])


def event_observer(gba, checks, route, elf):
    """No frame adjustment: sample after the same logical input as the image."""
    data = checks.reference(f"{route.name}-events.bin")
    length = sum(count for count, _ in route.segments)
    if route.game != checks.game or not length or len(data) != length*RECORD.size:
        raise ValueError(f"{checks.game} {route.name}: invalid event reference")
    addr = event_address(elf)
    row = dict(game=route.game, scene=route.name, flag=FLAGS[route.game], fields=0)
    checks.report.setdefault("event_checks", []).append(row)

    def compare(tick, keys):
        if tick != row["fields"] or tick >= length:
            raise ValueError(f"{route.game} {route.name}: nonconsecutive event field {tick}")
        expected = RECORD.unpack_from(data, tick*RECORD.size)
        actual = RECORD.unpack(native_event(route.game, gba, addr))
        for name, want, got in zip(FIELDS, expected, actual):
            if want != got:
                row["divergence"] = dict(tick=tick, keys=keys, field=name, expected=want, actual=got)
                raise ValueError(f"{route.game} {route.name}+{tick} keys={keys} {name}: "
                                 f"expected {want:#x}, got {got:#x}")
        row["fields"] += 1

    return compare
