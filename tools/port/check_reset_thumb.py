"""Execute the freestanding Thumb reset HAL on the host, never on real saves."""
from ctypes import CDLL, POINTER, sizeof
from subprocess import check_output

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

from tools.port.check_reset_state import State, SpriteLists
from tools.port.reset_contracts import ROOT, verified_images

ROM, RAM, SAVE = 0x08000000, 0x02000000, 0x0e000000
STOP = ROM + 0xff0


def main():
    build = ROOT / "build"
    nm = check_output(["arm-none-eabi-nm", build / "eb-reset.elf"], text=True)
    funcs = {name: int(addr, 16) for addr, kind, name in
             (line.split() for line in nm.splitlines()) if kind == "T"}
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(ROM, 4096)
    cpu.mem_write(ROM, (build / "eb-reset.bin").read_bytes())
    cpu.mem_map(RAM, 8192)
    cpu.mem_map(SAVE, 32768)

    def call(name, *args):
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            cpu.reg_write(reg, value)
        cpu.reg_write(UC_ARM_REG_SP, RAM + 8192)
        cpu.reg_write(UC_ARM_REG_LR, STOP | 1)
        cpu.emu_start(funcs[name] | 1, STOP, count=150000)
        if cpu.reg_read(UC_ARM_REG_PC) != STOP:
            raise RuntimeError(f"{name} did not return")
        return cpu.reg_read(UC_ARM_REG_R0)

    state, sprites = State(), SpriteLists()
    host = CDLL(str(build / "eb-reset-test.so"))
    host.eb_reset_prepare.argtypes = [POINTER(State), POINTER(SpriteLists)]
    host.eb_reset_prepare.restype = None
    host.eb_reset_prepare(state, sprites)
    call("eb_reset_prepare", RAM, RAM + 64)
    if (cpu.mem_read(RAM, sizeof(state)) != bytes(state) or
            cpu.mem_read(RAM + 64, sizeof(sprites)) != bytes(sprites)):
        raise ValueError("Thumb and host cold states differ")

    writes = []
    cpu.hook_add(UC_HOOK_MEM_WRITE, lambda uc, access, addr, size, value, data:
                 writes.append((addr, size, value)), begin=SAVE, end=SAVE+32767)
    for game, image in verified_images():
        choice = {"ebbr": 0, "ebgsb": 1}[game]
        base = SAVE + choice * 8192
        cpu.mem_write(SAVE, b"\xff" * 32768)
        writes.clear()
        if call("eb_save_begin", SAVE, choice) != base or writes != [
                (base+i, 1, 0) for i in reversed(range(8192))]:
            raise ValueError(f"{game}: incorrect Thumb save clear")
        cpu.mem_write(base + 8190, image[0x2f0ba7:0x2f0ba9])
        writes.clear()
        call("eb_save_begin", SAVE, choice)
        stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
        for i in range(6):
            if call("eb_save_record", SAVE, choice, i) != base + i * stride:
                raise ValueError(f"{game}: incorrect Thumb record address")
        if writes:
            raise ValueError(f"{game}: valid partition modified")
        print(f"{game}: Thumb cold state, SRAM byte writes and record addresses passed")


if __name__ == "__main__":
    main()
