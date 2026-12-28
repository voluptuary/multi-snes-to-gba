"""Trace the two patches' file menu decisions with synthetic in-memory SRAM."""
from ctypes import CDLL, POINTER, Structure, c_uint8, c_uint16, c_uint32

from tools.emu.frontend import Emulator
from tools.port.reset_contracts import ROOT, verified_images


class Row(Structure):
    _fields_ = [("parameter", c_uint16), ("occupied", c_uint8), ("name", c_uint8 * 6)]


def trace_actions(emu, stride, lib, cart, choice):
    """Select file 1, copy to 2, then confirm erase of file 1."""
    emu.unwatch()
    copy, erase, menu = 0xef0c15, 0xef0bfa, 0xc1ed5b
    actions, offer_copy, targets, confirm = 0xc1f07e, 0xc1f0df, 0xc1f14f, 0xc1f2a8
    for pc in (copy, erase, menu, actions, offer_copy, targets, confirm):
        emu.watch(pc)
    # Copy fills the last empty row. With Copy hidden, one Right now
    # selects Delete instead of two.
    keys = {900: "a", 950: "right", 990: "a", 1040: "a", 1100: "a",
            1140: "right", 1220: "a", 1260: "down", 1300: "a"}
    expected = [actions, offer_copy, targets, copy, menu, actions, confirm, erase, menu]
    initial = bytes(emu.sram[:8192])
    prefix = (c_uint8 * 20).from_buffer_copy(initial[:20])
    lib.eb_slot_copy.argtypes = [POINTER(c_uint8), c_uint32, c_uint32, c_uint32]
    lib.eb_slot_erase.argtypes = [POINTER(c_uint8), c_uint32, c_uint32, POINTER(c_uint8)]
    other = (1-choice)*8192
    cart[other:other+8192] = b"\xa5" * 8192
    while emu.frame < 1400:
        hit = emu.step(keys.get(emu.frame, 0))
        if not hit:
            continue
        regs = emu.regs()
        if (hit.pc != expected.pop(0) or regs["pbpc"] != hit.pc or regs["db"] != 0x7e
                or regs["m8"] or regs["x8"] or regs["e"]):
            raise ValueError(f"unexpected action state {hit} {regs}")
        if hit.pc == copy and (regs["a"], regs["x"]) != (1, 0):
            raise ValueError("unexpected copy direction")
        if hit.pc == erase and regs["a"] != 0:
            raise ValueError("unexpected erase target")
        if hit.pc == menu:
            ok = (lib.eb_slot_copy(cart, choice, 0, 1) if expected else
                  lib.eb_slot_erase(cart, choice, 0, prefix))
            if not ok or bytes(cart[other:other+8192]) != b"\xa5" * 8192:
                raise ValueError("native action failed or modified the other game")
            if bytes(cart[choice*8192:(choice+1)*8192]) != bytes(emu.sram[:8192]):
                raise ValueError("native action differs from original patch")
            pair = 2 * stride
            blank = initial[:20].ljust(stride, b"\0") * 2
            first = initial[:pair] if expected else blank
            if bytes(emu.sram[:8192]) != first + initial[:pair] + initial[2*pair:]:
                raise ValueError("unexpected save changes after menu action")
            if not expected:
                return
    raise ValueError("file action trace incomplete")


def check(game, image):
    lib = CDLL(str(ROOT / "build/eb-reset-test.so"))
    row_fn = lib.eb_file_row
    row_fn.argtypes = [POINTER(c_uint8), c_uint32, c_uint32, POINTER(Row)]
    row_fn.restype = c_uint32
    choice = {"ebbr": 0, "ebgsb": 1}[game]
    cart = (c_uint8 * 16384)()
    emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=False)
    try:
        menu, load, check_byte, occupied, blank = 0xc1ed5b, 0xef0a68, 0xc1ed7a, 0xc1ed82, 0xc1ede1
        ready = 0xc1ee28
        loop = 0xc1f805
        for pc in (loop, menu, load, check_byte, occupied, blank, ready):
            emu.watch(pc)
        expected = [loop, menu]
        probes = (1, 0, 255)
        for value in probes:
            expected.extend((load, check_byte, occupied if value else blank, ready))
        slot = -1
        for _ in range(1800):
            hit = emu.step("start" if emu.frame < 790 and emu.frame % 30 < 4 else 0)
            if not hit:
                continue
            regs = emu.regs()
            if (hit.pc != expected.pop(0) or regs["pbpc"] != hit.pc or regs["db"] != 0x7e
                    or regs["m8"] != (hit.pc == loop) or regs["x8"] or regs["e"]):
                raise ValueError(f"{game}: unexpected file menu state {hit} {regs}")
            if hit.pc == menu:
                # After validation: isolate the branch from checksum handling.
                stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
                offset = 0x4a if game == "ebbr" else 0x51
                for i, value in enumerate(probes):
                    start = 2*i*stride
                    emu.sram[start + offset] = value
                    emu.sram[start + offset+1] = 255
                    emu.sram[(2*i+1)*stride + offset] = int(not value)
                    emu.sram[start+0x1f8] = i+3
                    name = start + stride - 29
                    emu.sram[name:name+6] = bytes((0x71+i, 0x72, 0, 0x74, 0x75, 0x76))
                cart[choice*8192:(choice+1)*8192] = bytes(emu.sram[:8192])
            elif hit.pc == load:
                slot += 1
                if regs["a"] != slot:
                    raise ValueError(f"{game}: wrong source slot")
            elif hit.pc in (occupied, blank) and regs["a"] != probes[slot]:
                raise ValueError(f"{game}: wrong occupancy byte")
            elif hit.pc == ready:
                row = Row()
                flag = emu.u8(0x7eb49e+slot)
                name = emu.read(0x7e9ca2, 6) if flag else bytes(6)
                if (not row_fn(cart, choice, slot, row) or row.occupied != flag
                        or row.parameter != emu.u16(regs["d"]+0x1c) or bytes(row.name) != name):
                    raise ValueError(f"{game}: native row {slot} differs from patch")
            if not expected:
                trace_actions(emu, stride, lib, cart, choice)
                print(f"{game}: file rows, copy and confirmed erase verified")
                return
        raise ValueError(f"{game}: did not reach ${expected[0]:06X}")
    finally:
        emu.close()


if __name__ == "__main__":
    for game, image in verified_images():
        check(game, image)
