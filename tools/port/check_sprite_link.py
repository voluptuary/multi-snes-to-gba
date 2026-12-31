"""Check the sprite adapter code inside both actual linked GBA test images."""
import json
from pathlib import Path
from subprocess import check_output
from struct import pack, unpack, unpack_from

from tools.port.menu_probe import BUILD, MENU_CART, PROBE_CART
from tools.port.routine_probe import ProbeError
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)

RAM = 0x02000000
STATE = RAM + 0x1000
MODE = STATE + 2
REQUEST = RAM + 0x1020
OAM_GUARD = RAM + 0x1040
OAM = OAM_GUARD + 2
EXPECTED = (29, 0x4011, 0xA955, 0)


class SpriteCartridge:
    """Load symbols from the linked ELF and execute linked Thumb in its ROM."""
    def __init__(self, rom, elf):
        self.payload = rom.read_bytes()
        binary = elf.with_suffix(".bin").read_bytes()
        if len(binary) <= 192 or self.payload[192:len(binary)] != binary[192:]:
            raise ProbeError(f"{rom}: linked payload mismatch")
        symbols = check_output(["arm-none-eabi-readelf", "-Ws", elf], text=True)
        self.symbols = {}
        for line in symbols.splitlines():
            fields = line.split()
            if len(fields) >= 8 and fields[3] == "FUNC" and fields[6] != "UND":
                self.symbols[fields[7]] = int(fields[1], 16)
        self.digest = __import__("hashlib").sha256(self.payload).hexdigest()
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.cpu.mem_map(0x08000000, (len(self.payload)+4095) & ~4095,
                         UC_PROT_READ | UC_PROT_EXEC)
        self.cpu.mem_write(0x08000000, self.payload)
        self.cpu.mem_map(RAM, 0x4000)

    def call(self, name, *args):
        regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
        if len(args) > 4:
            raise ProbeError(f"{name}: too many register arguments")
        for reg, value in zip(regs, args):
            self.cpu.reg_write(reg, value)
        ret = RAM + 0x3000
        self.cpu.reg_write(UC_ARM_REG_SP, RAM + 0x4000)
        self.cpu.reg_write(UC_ARM_REG_LR, ret | 1)
        self.cpu.emu_start(self.symbols[name] | 1, ret, count=10000)
        if self.cpu.reg_read(UC_ARM_REG_PC) != ret:
            raise ProbeError(f"{name}: linked Thumb timeout")
        return self.cpu.reg_read(UC_ARM_REG_R0)


def check(cart):
    for symbol in ("eb_sprite_mode_decode", "eb_sprite_native_configure",
                   "eb_sprite_oam_record"):
        if symbol not in cart.symbols:
            raise ProbeError(f"{cart.digest}: missing linked adapter symbol {symbol}")
    if cart.call("eb_sprite_native_configure", STATE, 0x61) != 1:
        raise ProbeError(f"{cart.digest}: reachable source mode $61 rejected")
    state = cart.cpu.mem_read(STATE, 10)
    mode = state[2:]
    # Independently assert the native shape/size pair, name select and source
    # VRAM base derived from the patched source byte.
    if (state[0] != 0x61 or unpack_from("<xH", mode, 5)[0] != 0x2000
            or mode[:5] != bytes((0, 1, 0, 2, 0))):
        raise ProbeError(f"{cart.digest}: wrong decoded OBJ mode {mode.hex()}")

    # request ABI: x, y, attr2, size; OAM record is four little-endian words.
    cart.cpu.mem_write(REQUEST, pack("<HHHBx", 17, 29, 0xA955, 1))
    if cart.call("eb_sprite_oam_record", MODE, REQUEST, OAM) != 1:
        raise ProbeError(f"{cart.digest}: reachable large OAM record rejected")
    large = unpack("<4H", cart.cpu.mem_read(OAM, 8))
    if large != (29, 0x8011, 0xA955, 0):
        raise ProbeError(f"{cart.digest}: wrong large OAM record {large}")
    if cart.call("eb_sprite_native_configure", STATE, 0x62) != 1:
        raise ProbeError(f"{cart.digest}: static source mode $62 rejected")
    state = cart.cpu.mem_read(STATE, 10)
    if (state[0] != 0x62 or state[2:7] != bytes((0, 1, 0, 2, 0))
            or unpack_from("<H", state, 8)[0] != 0x4000):
        raise ProbeError(f"{cart.digest}: wrong static OBJ state {state.hex()}")
    cart.cpu.mem_write(REQUEST, pack("<HHHBx", 17, 29, 0xA955, 0))
    cart.cpu.mem_write(OAM_GUARD, pack("<6H", 0xa55a, 0, 0, 0, 0, 0x5aa5))
    if cart.call("eb_sprite_oam_record", MODE, REQUEST, OAM) != 1:
        raise ProbeError(f"{cart.digest}: small OAM record rejected")
    actual = unpack("<4H", cart.cpu.mem_read(OAM, 8))
    guards = unpack("<H", cart.cpu.mem_read(OAM_GUARD, 2))[0], \
             unpack("<H", cart.cpu.mem_read(OAM+8, 2))[0]
    if actual != EXPECTED or guards != (0xa55a, 0x5aa5):
        raise ProbeError(f"{cart.digest}: expected small OAM {EXPECTED}, got {actual}")

    # A deliberately corrupted decoded size must be detected by the same
    # independent expected-record check, rather than accepted as a passing
    # fixture or silently widened.
    cart.cpu.mem_write(REQUEST, pack("<HHHBx", 17, 29, 0xA955, 1))
    expected_large = (29, 0x8011, 0xa955, 0)
    if (cart.call("eb_sprite_oam_record", MODE, REQUEST, OAM) != 1
            or unpack("<4H", cart.cpu.mem_read(OAM, 8)) != expected_large):
        raise ProbeError(f"{cart.digest}: static large OAM control failed")
    cart.cpu.mem_write(MODE + 3, b"\x03")
    if cart.call("eb_sprite_oam_record", MODE, REQUEST, OAM) != 1:
        raise ProbeError(f"{cart.digest}: large negative-control record rejected")
    broken = unpack("<4H", cart.cpu.mem_read(OAM, 8))
    if broken == expected_large:
        raise ProbeError(f"{cart.digest}: deliberately broken size mapping passed")
    return {"sha256": cart.digest, "small_oam": list(actual),
            "oam_guards": list(guards), "broken_fixture_oam": list(broken),
            "negative_control_caught": broken != expected_large,
            "status": "passed"}


def main():
    report = {"status": "running", "links": []}
    path = BUILD / "sprite-link-check.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    try:
        for rom, elf in ((MENU_CART, BUILD / "menu-cart.elf"),
                         (PROBE_CART, BUILD / "menu-probe.elf")):
            report["links"].append(check(SpriteCartridge(rom, elf)))
        report["status"] = "passed"
        return 0
    except Exception as exc:
        report.update(status="failed", error=str(exc))
        raise
    finally:
        path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
