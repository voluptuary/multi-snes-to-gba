"""Compare the native reset fields with both verified cold-start paths."""
from ctypes import CDLL, POINTER, Structure, byref, c_uint8, c_uint16, memset, sizeof

from tools.port.reset_contracts import ROOT, verified_images


class State(Structure):
    _fields_ = [(name, c_uint16) for name in (
        "callback_selector", "seed_lo", "seed_hi", "mode", "field_a1",
        "field_a3", "field_2402")] + [("field_09", c_uint8), ("display_shadow", c_uint8)]


if __name__ == "__main__":
    seed = CDLL(str(ROOT / "build/eb-reset-test.so")).eb_reset_seed
    seed.argtypes = [POINTER(State)]
    seed.restype = None
    for game, image in verified_images():
        state = State()
        memset(byref(state), 0xa5, sizeof(state))
        seed(state)
        # Operand offsets of the immediate loads, not the destination addresses.
        for (name, kind), offset in zip(State._fields_, (
                0x8134, 0x8122, 0x8128, 0x812e, 0x8113, 0x8113, 0x811c, 0x8b1c, 0x8019)):
            expected = int.from_bytes(image[offset:offset + sizeof(kind)], "little")
            if getattr(state, name) != expected:
                raise ValueError(f"{game}: {name} should be {expected:#x}")
        print(f"{game}: native reset fields match")
