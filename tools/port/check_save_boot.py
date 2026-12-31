from collections import Counter
from hashlib import sha256

from unicorn import UC_HOOK_MEM_WRITE

from tools.emu.frontend import Emulator
from tools.port.check_reset_thumb import test_record
from tools.port.reset_contracts import ROOT
from tools.port.routine_probe import ProbeError, RAM


SAVE = 0x0e000000
PARTITION = 8192
ENTRY, RETURN = 0xef0b9e, 0xef0bf9
COPY, FILL = 0xc08eed, 0xc08f15


def boot_cases(image):
    stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
    prefix = image[0x2f0591:0x2f05a5]
    valid = bytearray([0xa5])*PARTITION
    valid[-2:] = image[0x2f0ba7:0x2f0ba9]
    for record in range(6):
        start = record*stride
        valid[start:start+stride] = prefix + test_record(stride, 13+record//2)[len(prefix):]
    for marker in (0x00, 0xff):
        yield f"format/{marker:02x}", bytes([marker])*PARTITION
    for kind, offset in (("header", 0), ("payload", 32)):
        for mask in range(64):
            if kind == "header" and not mask:
                continue
            data = valid.copy()
            for record in range(6):
                if mask & (1 << record):
                    data[record*stride+offset+record] ^= 1
            yield f"{kind}/{mask:02x}", bytes(data)


def cold_boot(game, data, where):
    emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=False)
    try:
        if len(emu.sram) != PARTITION:
            raise ProbeError(f"{where}: unexpected source SRAM size {len(emu.sram)}")
        emu.sram[:] = data
        for pc in (ENTRY, RETURN, COPY, FILL):
            emu.watch(pc)
        calls = Counter()
        before = None
        for _ in range(32):
            hit = emu.run(64)
            r = emu.regs()
            if (not hit or hit.pc != r["pbpc"] or r["e"] or r["db"] != 0x7e
                    or r["x8"] or r["m8"] != (hit.pc == FILL) or r["p"] & 8):
                raise ProbeError(f"{where}: unexpected reset state {r}")
            if before is None:
                if hit.pc != ENTRY or bytes(emu.sram) != data:
                    raise ProbeError(f"{where}: unexpected initial SRAM or entry {r}")
                before = r
            elif hit.pc == RETURN:
                if (r["s"], r["d"]) != (before["s"], before["d"]):
                    raise ProbeError(f"{where}: unbalanced save return {r}")
                return bytes(emu.sram), emu.wram[0x9f79], calls
            elif hit.pc in (COPY, FILL):
                calls[hit.pc] += 1
            else:
                raise ProbeError(f"{where}: repeated save entry")
        raise ProbeError(f"{where}: missing save return")
    finally:
        emu.close()


def check_save_boot(game, image, links):
    choice = ("ebbr", "ebgsb").index(game)
    offset = choice*PARTITION
    prefix = image[0x2f0591:0x2f05a5]
    other = bytes(range(256))*128
    coverage = Counter()
    calls = Counter()
    losses = Counter()
    if len({link.digest for link in links}) != len(links) or not links:
        raise ProbeError(f"{game}: missing or duplicate save links")
    for name, data in boot_cases(image):
        where = f"{game} $EF:0B9E {name} sram={sha256(data).hexdigest()}"
        expected, mask, observed = cold_boot(game, data, where)
        calls.update(observed)
        losses[mask] += 1
        initial = other[:offset]+data+other[offset+PARTITION:]
        result = other[:offset]+expected+other[offset+PARTITION:]
        for link in links:
            cpu = link.cpu
            cpu.mem_map(SAVE, len(initial))
            try:
                cpu.mem_write(SAVE, initial)
                cpu.mem_write(RAM+0xc00, prefix)
                writes = []

                def observe(cpu, access, address, size, value, user):
                    writes.append((address-SAVE-offset, size))

                hook = cpu.hook_add(UC_HOOK_MEM_WRITE, observe, begin=SAVE, end=SAVE+len(initial)-1)
                try:
                    actual_mask = link.call("eb_save_startup", SAVE, choice, RAM+0xc00, RAM,
                                            instruction_limit=1000000)
                finally:
                    cpu.hook_del(hook)
                actual = bytes(cpu.mem_read(SAVE, len(initial)))
            finally:
                cpu.mem_unmap(SAVE, len(initial))
            label = f"{where} {link.digest}"
            if actual_mask != mask:
                raise ProbeError(f"{label}: expected lost slots {mask}, got {actual_mask}")
            if actual != result:
                i = next(i for i in range(len(initial)) if actual[i] != result[i])
                raise ProbeError(f"{label} SRAM +{i:#x}: expected {result[i]}, got {actual[i]}")
            if any(size != 1 or not 0 <= pos < PARTITION for pos, size in writes):
                raise ProbeError(f"{label}: invalid write size or partition")
            if name.startswith("format/") and writes[-2:] != [(8190, 1), (8191, 1)]:
                raise ProbeError(f"{label}: marker must commit last")
            if name == "payload/00" and writes:
                raise ProbeError(f"{label}: clean restart modified SRAM")
            coverage[link.digest] += 1
    return dict(links=dict(coverage), copies=calls[COPY], fills=calls[FILL],
                lost_masks={str(k): v for k, v in sorted(losses.items())})
