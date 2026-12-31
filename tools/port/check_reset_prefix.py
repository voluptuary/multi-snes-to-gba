from tools.emu.frontend import Emulator
from tools.port.native_reset import FIELDS, FIRST_CALL, NESTED_CALL
from tools.port.routine_probe import ProbeError, RAM


def check_prefix(game, source, reset, links):
    if not links or list(reset.checkpoints) != [FIRST_CALL, NESTED_CALL]:
        raise ProbeError(f"{game}: incomplete cold reset coverage")
    guard = bytes(range(16))
    count = 0
    for pattern in (0xa5, 0x5a):
        emu = Emulator(str(source), render=False)
        try:
            for pc in (0xc08000, FIRST_CALL, NESTED_CALL):
                emu.watch(pc)
            hit = emu.run(1)
            if not hit or hit.pc != 0xc08000:
                raise ProbeError(f"{game}: missing reset trampoline")
            emu.wram[:] = bytes([pattern])*len(emu.wram)
            expected = bytearray(65536) + bytes([pattern])*65536
            for pc, state in reset.checkpoints.items():
                hit = emu.run(10)
                regs = emu.regs()
                where = f"{game} reset ${pc:06X} pattern={pattern:#04x}"
                if not hit or hit.pc != pc or regs["pbpc"] != pc or regs["e"]:
                    raise ProbeError(f"{where}: expected native entry, got {regs}")
                for reg in ("a", "x", "y", "s", "d", "db", "p"):
                    if regs[reg] != state[reg]:
                        raise ProbeError(f"{where} {reg}: expected {state[reg]}, got {regs[reg]}")
                for offset, _, width in FIELDS:
                    if offset in state["fields"]:
                        expected[offset:offset+width] = state["fields"][offset].to_bytes(width, "little")
                ret = 0xc0813c if pc == FIRST_CALL else 0xc08b25
                sp = state["s"]+1
                expected[sp:sp+3] = ret.to_bytes(3, "little")
                actual = bytes(emu.wram)
                if actual != expected:
                    i = next(i for i, (a, b) in enumerate(zip(expected, actual)) if a != b)
                    raise ProbeError(f"{where} WRAM +{i:#x}: expected {expected[i]}, got {actual[i]}")
                count += 1
            fields = b"".join(actual[pos:pos+width] for pos, _, width in FIELDS)
            for link in links:
                link.cpu.mem_write(RAM, guard + bytes([pattern])*len(fields) + guard)
                link.call("eb_reset_seed", RAM+len(guard))
                data = bytes(link.cpu.mem_read(RAM, len(fields)+2*len(guard)))
                if data != guard+fields+guard:
                    raise ProbeError(f"{where} {link.digest}: expected {(guard+fields+guard).hex()}, got {data.hex()}")
        finally:
            emu.close()
    return dict(reset.report(), checkpoints=count, fields=len(FIELDS))
