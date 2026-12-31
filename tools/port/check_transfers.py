from hashlib import sha256
from itertools import product

from unicorn import UC_HOOK_MEM_WRITE

from tools.port.routine_probe import PROBE_D, RAM, ProbeError, source_calls


def transfer_cases(copy):
    lengths = (0, 1, 2, 3, 20, 0x4d, 0x9d, 255, 256, 257, 0x1d9, 0x2ba,
               0x500, 0x550, 0x8001, 0xffff)
    if copy:
        yield from product(lengths, (0, 1, -1, 0x580), (0,))
    else:
        yield from product((*lengths, 0x2000), (0,), (0, 0x7f, 0x80, 0xff))


def check_transfer(game, row, links, *, rebuilt=None):
    if not links:
        raise ProbeError(f"{game} {row.name}: missing transfer link")
    total = 0
    start = 0x4000
    with source_calls(game, row.start, "RTL", set_flags=True, entry_m8=row.m8,
                      rebuilt=rebuilt) as (ram, invoke):
        for index, (count, distance, byte) in enumerate(transfer_cases(row.copy)):
            flags = (index & 3) | ((index & 12) << 4)
            n = count if count <= 0x8000 else 0
            dst, src = 16, 16+distance
            length = max(src, dst)+n+16
            initial = bytes((i*37 + index*11 + (i >> 8)) & 255 for i in range(length))
            ram[start:start+length] = initial
            for offset, pos in ((row.destination, dst), (row.source, src)):
                if offset is not None:
                    p = PROBE_D+offset
                    ram[p:p+3] = (0x7e0000+start+pos).to_bytes(3, "little")
            a, x = (count, 0x8765) if row.copy else (0xa500 | byte, count)
            after = invoke(a, x, 0x4567, flags, return_frames=max(3, 1+(n+2047)//2048))
            expected = bytes(ram[start:start+length])
            where = (f"{game} ${row.start:06X} case={index} A={a:#06x} X={x:#06x} "
                     f"distance={distance} flags={flags:#04x}")
            registers = (after["a"], after["x"], after["y"], after["p"] & 0xf3)
            for link in links:
                link.cpu.mem_write(RAM, initial)
                writes = []

                def observe(cpu, access, address, size, value, user):
                    writes.append((address-RAM, size))

                hook = link.cpu.hook_add(UC_HOOK_MEM_WRITE, observe, begin=RAM, end=RAM+0x2fff)
                try:
                    packed = link.call(row.name, RAM+dst, RAM+src if row.copy else a, count,
                                       instruction_limit=100+20*n)
                finally:
                    link.cpu.hook_del(hook)
                y = packed >> 16
                result = (packed & 65535, x, y, (flags & 0x41) | (y >> 8 & 0x80) | (2 if not y else 0))
                if result != registers:
                    raise ProbeError(f"{where} {link.digest}: expected {registers}, got {result}")
                actual = bytes(link.cpu.mem_read(RAM, length))
                if actual != expected:
                    i = next(i for i, pair in enumerate(zip(expected, actual)) if pair[0] != pair[1])
                    raise ProbeError(f"{where} {link.digest} byte +{i:#x}: expected {expected[i]}, got {actual[i]}")
                if writes != [(dst+i, 1) for i in reversed(range(n))]:
                    raise ProbeError(f"{where} {link.digest}: expected {n} descending byte stores, "
                                     f"got {len(writes)} starting with {writes[:3]}")
            total += 1
    return total


def check_transfers(game, image, transfers, links, *, rebuilt=None):
    return {f"${pc:06X}": dict(cases=check_transfer(game, row, links, rebuilt=rebuilt),
                              source_sha256=sha256(image[pc-0xc00000:row.end-0xc00000]).hexdigest())
            for pc, row in transfers.items()}
