"""Compare the native reset fields with both verified cold-start paths."""
from ctypes import CDLL, POINTER, Structure, addressof, byref, c_uint8, c_uint16, c_uint32, c_void_p, memset, sizeof

from tools.port.reset_contracts import ROOT, verified_images


class State(Structure):
    _fields_ = [(name, c_uint16) for name in (
        "callback_selector", "seed_lo", "seed_hi", "mode", "field_a1",
        "field_a3", "field_2402")] + [("field_09", c_uint8), ("display_shadow", c_uint8)]


class SpriteLists(Structure):
    _fields_ = [("queues", c_uint16 * 4), ("cursors", c_uint16 * 3),
                ("remaining", c_uint8), ("lists", (c_uint8 * 512) * 2),
                ("high", (c_uint8 * 32) * 2), ("published", c_uint8),
                ("scroll", c_uint16 * 8), ("saved", (c_uint16 * 2) * 8)]


def check_publish(lib, image):
    prepare = lib.eb_reset_prepare
    prepare.argtypes = [POINTER(State), POINTER(SpriteLists)]
    prepare.restype = None
    state, sprites = State(), SpriteLists()
    # Distinct source values and sentinels expose wrong strides/list writes.
    for i in range(8):
        sprites.scroll[i] = 0x8000 + i
        sprites.saved[i][1] = 0xffff
    prepare(state, sprites)
    if sprites.published != 1 or state.mode != (1 ^ image[0x8b87]):
        raise ValueError("wrong published or next mode")
    if bytes(sprites.high) != b"\x80" + bytes(63):
        raise ValueError("wrong high table write")
    for i in range(8):
        if list(sprites.saved[i]) != [0x8000 + i, 0xffff]:
            raise ValueError("wrong interleaved scroll copy")


def check_sprites(lib, image, mode):
    reset = lib.eb_sprite_lists_reset
    reset.argtypes = [POINTER(SpriteLists), c_uint16]
    reset.restype = None
    sprites = SpriteLists()
    memset(byref(sprites), 0xa5, sizeof(sprites))
    reset(sprites, mode)
    index = 0 if mode == 1 else 1
    start = (0x88cd, 0x89f3)[index]
    cursors = [int.from_bytes(image[p:p+2], "little")
               for p in (start+1, start+7, start+13)]
    if any(sprites.queues) or list(sprites.cursors) != cursors or sprites.remaining != image[start+19]:
        raise ValueError(f"mode {mode}: wrong sprite list metadata")
    expected = [bytearray([0xa5]) * 512 for _ in range(2)]
    for page in range(2):
        pc = start + 30 + page * 132
        for op, offset in zip(image[pc:pc+128:2], image[pc+1:pc+128:2]):
            if op != 0x85:
                raise ValueError("expected direct-page STA")
            expected[index][page * 256 + offset] = image[start+24]
    if bytes(sprites.lists) != b"".join(expected):
        raise ValueError(f"mode {mode}: incorrect sprite writes")


def check_save(lib, game, image):
    begin = lib.eb_save_begin
    begin.argtypes = [POINTER(c_uint8), c_uint32]
    begin.restype = c_void_p
    size = 1024 << image[0xffd8]
    index = {"ebbr": 0, "ebgsb": 1}[game]
    start = index * size
    marker = image[0x2f0ba7:0x2f0ba9]
    record = lib.eb_save_record
    record.argtypes = [POINTER(c_uint8), c_uint32, c_uint32]
    record.restype = c_void_p
    stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
    count = int.from_bytes(image[0x2f069c:0x2f069e], "little")
    if count * stride > size - 2:
        raise ValueError("save records overlap marker")
    memory = (c_uint8 * (size * 4))()
    for i in range(count):
        if record(memory, index, i) != addressof(memory) + start + i * stride:
            raise ValueError(f"{game}: record {i} mapped to wrong address")
    for g, i in ((2, 0), (index, count), (index, 0xffffffff)):
        if record(memory, g, i):
            raise ValueError("accepted invalid save record")
    for stored in (marker, marker[::-1], b"\xff\xff", b"\0\0"):
        memset(memory, 0xa5, sizeof(memory))
        memory[start+size-2:start+size] = stored
        expected = bytearray(memory)
        if stored != marker:
            expected[start:start+size] = bytes(size)
        if begin(memory, index) != addressof(memory) + start or bytes(memory) != expected:
            raise ValueError(f"{game}: incorrect save selection or fill")
        for invalid in (2, 256, 0xffffffff):
            if begin(memory, invalid) or bytes(memory) != expected:
                raise ValueError("invalid choice modified SRAM")


if __name__ == "__main__":
    lib = CDLL(str(ROOT / "build/eb-reset-test.so"))
    seed = lib.eb_reset_seed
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
        for mode in (state.mode, 0, 2, 0x101, 0xffff):
            check_sprites(lib, image, mode)
        check_publish(lib, image)
        check_save(lib, game, image)
        print(f"{game}: reset fields, sprite lists, publication and save isolation match")
