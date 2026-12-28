"""Trace the two patches' file menu decisions with synthetic in-memory SRAM."""
from tools.emu.frontend import Emulator
from tools.port.reset_contracts import ROOT, verified_images


def check(game, image):
    emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=False)
    try:
        menu, load, check_byte, occupied, blank = 0xc1ed5b, 0xef0a68, 0xc1ed7a, 0xc1ed82, 0xc1ede1
        for pc in (menu, load, check_byte, occupied, blank):
            emu.watch(pc)
        expected = [menu]
        probes = (1, 0, 255)
        for value in probes:
            expected.extend((load, check_byte, occupied if value else blank))
        slot = -1
        for _ in range(1800):
            hit = emu.step("start" if emu.frame % 30 < 4 else 0)
            if not hit:
                continue
            regs = emu.regs()
            if (hit.pc != expected.pop(0) or regs["pbpc"] != hit.pc or regs["db"] != 0x7e
                    or regs["m8"] or regs["x8"] or regs["e"]):
                raise ValueError(f"{game}: unexpected file menu state {hit} {regs}")
            if hit.pc == menu:
                # After validation: isolate the branch from checksum handling.
                stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
                offset = 0x4a if game == "ebbr" else 0x51
                for i, value in enumerate(probes):
                    emu.sram[2*i*stride + offset] = value
                    emu.sram[(2*i+1)*stride + offset] = int(not value)
            elif hit.pc == load:
                slot += 1
                if regs["a"] != slot:
                    raise ValueError(f"{game}: wrong source slot")
            elif hit.pc in (occupied, blank) and regs["a"] != probes[slot]:
                raise ValueError(f"{game}: wrong occupancy byte")
            if not expected:
                print(f"{game}: menu and three primary-record branches verified")
                return
        raise ValueError(f"{game}: did not reach ${expected[0]:06X}")
    finally:
        emu.close()


if __name__ == "__main__":
    for game, image in verified_images():
        check(game, image)
