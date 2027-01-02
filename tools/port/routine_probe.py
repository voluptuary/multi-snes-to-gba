from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
from subprocess import check_output

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

from tools.emu.frontend import Emulator
from tools.port.reset_contracts import ROOT

ROM, RAM = 0x08000000, 0x02000000
RETURN = RAM + 0x3000
PROBE_D = 0x1d00


class ProbeError(RuntimeError):
    pass


@contextmanager
def comparison_report(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    report = {"status": "running", "games": {}}
    path.write_text(json.dumps(report)+"\n")
    try:
        yield report
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    else:
        report["status"] = "passed"
    finally:
        path.write_text(json.dumps(report, indent=2)+"\n")


class Thumb:
    def __init__(self, elf: Path, payload: bytes):
        self.digest = sha256(payload).hexdigest()
        symbols = check_output(["arm-none-eabi-nm", "--defined-only", elf], text=True)
        self.symbols = {name: int(address, 16) for address, kind, name in
                        (line.split() for line in symbols.splitlines())
                        if kind in ("T", "R") or (kind in ("t", "r") and name.endswith("_collision"))}
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpu.mem_map(ROM, (len(payload)+4095) & ~4095, UC_PROT_READ | UC_PROT_EXEC)
        self.cpu.mem_write(ROM, payload)
        self.cpu.mem_map(RAM, 0x4000)

    def call(self, name: str, *args: int, instruction_limit=10000) -> int:
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        if len(args) > len(regs):
            raise ProbeError(f"{name}: stack parameters unsupported")
        for reg, value in zip(regs, args):
            self.cpu.reg_write(reg, value)
        self.cpu.reg_write(UC_ARM_REG_SP, RAM+0x4000)
        self.cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
        self.cpu.emu_start(self.symbols[name] | 1, RETURN, count=instruction_limit)
        if self.cpu.reg_read(UC_ARM_REG_PC) != RETURN:
            raise ProbeError(f"{name}: Thumb return timeout")
        return self.cpu.reg_read(UC_ARM_REG_R0)


class Cartridge(Thumb):
    def __init__(self, rom: Path, elf: Path):
        payload = rom.read_bytes()
        binary = elf.with_suffix(".bin").read_bytes()
        if len(binary) <= 192 or payload[192:len(binary)] != binary[192:]:
            raise ProbeError(f"{rom}: linked payload mismatch")
        super().__init__(elf, payload)


@contextmanager
def source_calls(game: str, entry: int, ret: str, *, set_flags=False, block_exits=(), rebuilt=None,
                 entry_m8=False, writes=None, low_page=False, bank_zero=None, with_sram=False,
                 nmi_wait=False, entry_x8=False, exit_x8=False, repeat_entry=False, watch_divider=False):
    # Host-only reset shim in the in-memory $00:8141 mirror. D=$1D00
    # leaves room for local DP frames below it, S=$1FFF for return frames.
    if (not 0xc00000 <= entry <= 0xffffff or ret not in ("RTS", "RTL")
            or ((entry_m8 or entry_x8) and not set_flags)):
        raise ProbeError(f"${entry:06X}: unsupported source ABI")
    setup = bytes.fromhex("18 fb 78 d8 a9 7e 48 ab c2 30 a2 ff 1f 9a a9") + pack("<H", PROBE_D) + b"\x5b"
    origin = 0x8141
    if nmi_wait:
        # Leave the original native NMI vector and $00:8147 trampoline
        # intact. Enable interrupts once, before loading the first case.
        if (entry not in (0xc08726, 0xc08744) or ret != "RTL" or not low_page
                or block_exits or bank_zero or writes is None):
            raise ProbeError("unsupported interrupt probe")
        origin = 0x8000
        setup += bytes.fromhex("e2 20 a9 80 8f 00 42 00")
    # Bank-zero queue cursors occupy $00/$01. Keep their caller's inputs
    # outside both the queue and the private direct-page stack.
    args = 0x1b00 if low_page else 0
    load = b"\xc2\x30"+b"".join(pack("<BH", op, args+offset)
                                for op, offset in ((0xad,0), (0xae,2), (0xac,4)))
    if set_flags:
        # Push one status byte before loading the three words. PLP restores
        # the requested arithmetic flags without changing A, X, Y or S.
        load = b"\xe2\x20\xad"+pack("<H", args+6)+b"\x48"+load+b"\x28"
    call = (b"\x20"+pack("<H", entry & 65535) if ret == "RTS"
            else b"\x22"+entry.to_bytes(3, "little"))
    begin = origin+len(setup)+4
    stop = begin+len(load)+len(call)
    bank = entry >> 16 if ret == "RTS" else 0xc0
    # JSR/RTS keeps PBR. Install the short-call loop in the callee's
    # own bank and jump there once from the bank-zero reset mirror.
    if entry >> 16 == bank and origin <= (entry & 65535) < stop+2:
        raise ProbeError("source routine overlaps probe")
    shim = setup+b"\x5c"+pack("<HB", begin, bank)
    loop = (bank-0xc0)*65536+begin
    resume = bank*65536+stop
    if rebuilt is None:
        rebuilt = ROOT / "build/collection" / game / "rebuilt.sfc"
    emu = Emulator(str(rebuilt), render=False)
    try:
        # For a balanced inner block, return at each exclusive boundary
        # before the next effect (script execution, audio or map load).
        for pc in block_exits:
            if ret != "RTL" or not entry < pc <= (entry | 0xffff):
                raise ProbeError(f"${entry:06X}: invalid source block exit ${pc:06X}")
            emu.rom[pc-0xc00000] = 0x6b
        if nmi_wait:
            emu.rom[0xfffc:0xfffe] = pack("<H", origin)
            emu.reset()
            emu.watch(0xc0818e)
            emu.watch(0x4200, 0x437f, kind="w", brk=False)
        emu.rom[origin:begin] = shim
        emu.rom[loop:loop+len(load)+len(call)+2] = load+call+bytes((0x80, 254+begin-stop))
        emu.watch(entry)
        emu.watch(resume)
        if bank_zero:
            emu.watch(bank_zero[0])
        if writes is not None:
            emu.watch(0x2100, 0x2143, kind="w", brk=False)
            if watch_divider:
                emu.watch(0x4204, 0x4206, kind="w", brk=False)
            capacity = 192 if repeat_entry else 64
            emu.log_start(capacity)

        def invoke(a: int, x: int = 0, y: int = 0, flags: int = 0, *, return_frames=3, visits=1):
            emu.wram[args:args+6] = pack("<3H", a, x, y)
            if set_flags:
                emu.wram[args+6] = (flags & 0xc3) | 4 | (0x20 if entry_m8 else 0) | (16 if entry_x8 else 0)
            interior = (bank_zero[0],)*visits if bank_zero else ()
            if nmi_wait:
                interior = (0xc0818e,)
            if repeat_entry and y <= 128:
                # The shift's DEY is both the call entry and loop header.
                interior = (entry,)*y
            for step, expected in enumerate((entry, *interior, resume)):
                hit = emu.run(return_frames if expected == resume else 3)
                r = emu.regs()
                if nmi_wait and expected == 0xc0818e:
                    if (not hit or hit.pc != expected or r["pbpc"] != expected or r["e"]
                            or r["db"] or r["d"] or not r["m8"] or r["x8"] or emu.wram[43]):
                        raise ProbeError(f"{game} ${entry:06X}: invalid NMI latch {r}")
                    continue
                if bank_zero and expected == bank_zero[0]:
                    if (not hit or hit.pc != expected or r["pbpc"] != expected or r["e"]
                            or r["db"] or r["d"] or r["x8"] or r["p"] & 8
                            or bool(r["m8"]) != bank_zero[1]):
                        raise ProbeError(f"{game} ${expected:06X}: invalid bank-zero call {r}")
                    continue
                if (not hit or hit.pc != expected or r["pbpc"] != expected or r["e"]
                        or r["db"] != 0x7e or r["d"] != PROBE_D or r["p"] & 8
                        or bool(r["x8"]) != (entry_x8 if expected == entry else exit_x8)):
                    raise ProbeError(f"{game} ${expected:06X}: wrong source contract {r}")
                if expected == entry and step:
                    if (r["y"] != y-step or r["s"] != 0x1ffc or r["x"] != x
                            or bool(r["m8"]) != entry_m8):
                        raise ProbeError(f"{game} ${entry:06X}: invalid shift loop {r}")
                    continue
                if expected == entry and (bool(r["m8"]) != entry_m8
                                          or (r["a"], r["x"], r["y"]) != (a, x, y)
                                          or (set_flags and r["p"] & 0xc3 != flags & 0xc3)
                                          or r["s"] != 0x1fff-(2 if ret == "RTS" else 3)):
                    raise ProbeError(f"{game} ${entry:06X}: wrong entry {r}")
                if nmi_wait and expected == entry:
                    # Discard only the host's one-time NMITIMEN setup.
                    if any(h is None or h.kind == "write" and (h.addr,h.value) != (0x4200,128)
                           for h in emu.log()):
                        raise ProbeError("unexpected setup writes")
            if r["s"] != 0x1fff:
                raise ProbeError(f"{game} ${entry:06X}: unbalanced stack")
            if writes is not None:
                hits = emu.log()
                if len(hits) >= capacity:
                    raise ProbeError("source event log overflow")
                writes[:] = [(hit.pc, hit.addr, hit.value) for hit in hits if hit.kind == "write"]
            return r

        if with_sram:
            if len(emu.sram) != 8192:
                raise ProbeError(f"{game}: unexpected source save geometry")
            yield emu.wram, invoke, emu.sram
        else:
            yield emu.wram, invoke
    finally:
        emu.close()
