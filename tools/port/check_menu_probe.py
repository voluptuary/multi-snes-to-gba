"""Run the linked menu in a host-only mGBA overlay. Never write a ROM/save."""
from ctypes import CDLL, c_uint8
import subprocess
import sys

from tools.port.menu_probe import BUILD, ROOT

ENGINE = 0x08c00000
SAVE = 0x0e000000
MAP = 0x06008000


def run(retained=None):
    rom = BUILD / "The EarthBound Collection - Opening.gba"
    original = (BUILD / "engine.bin").read_bytes()
    probe = (BUILD / "menu-probe.bin").read_bytes()
    if len(probe) < len(original) or len(probe) > 0x300000:
        raise ValueError("invalid menu link extent")
    with rom.open("rb") as source:
        source.seek(ENGINE - 0x08000000)
        before = source.read(len(probe))
    if before != original.ljust(len(probe), b"\xff"):
        raise ValueError("opening engine mismatch or occupied link space")
    gba = CDLL(str(ROOT / "build/test.so"))
    if gba.gba_open(bytes(rom)):
        raise RuntimeError("mGBA could not open the development image")
    for i, byte in enumerate(probe):
        if before[i] != byte:
            gba.gba_change_rom(ENGINE+i, byte)

    def read(address, size):
        buf = (c_uint8 * size)()
        gba.gba_block(address, size, buf)
        return bytes(buf)

    def advance(keys, frames):
        gba.gba_keys(keys)
        for _ in range(frames):
            gba.gba_frame()

    def press(key):
        advance(key, 3)
        advance(0, 5)

    def label(x, y, text):
        raw = read(MAP + 2*(32*y+x), 2*len(text))
        if raw != b"".join((ord(c)-32).to_bytes(2, "little") for c in text):
            raise ValueError(f"expected {text!r} at {x},{y}; got {raw.hex()}")

    if read(ENGINE, len(probe)) != probe:
        raise ValueError("memory overlay differs from link")
    prefix = bytes(range(1, 21))
    fixture = bytearray(b"\xa5" * 32768)
    for game, stride in enumerate((0x550, 0x500)):
        start = game * 8192
        occupied = bytearray(prefix.ljust(stride, b"\0"))
        offset = 0x51 if game else 0x4a
        occupied[offset] = 1
        occupied[0x1c] = 1
        occupied[0x1e + (offset & 1)] = 1
        fixture[start:start+6*stride] = occupied*2 + prefix.ljust(stride, b"\0")*4
        fixture[start+8190:start+8192] = (0x493 if game else 0x530).to_bytes(2, "little")
    if retained is not None:
        if len(retained) != len(fixture):
            raise ValueError("incomplete SRAM snapshot")
        fixture[:] = retained
    for i, byte in enumerate(fixture):
        gba.gba_write8(SAVE+i, byte)
    seen = set()
    for attempt in range(2):
        advance(0, 520)
        if attempt:
            advance(64, 3)
            advance(0, 70)
        advance(1, 3)
        advance(0, 290)
        game = gba.gba_read(0x0300039c)
        if game not in (0, 1) or game in seen:
            raise ValueError("wrong launcher choice")
        seen.add(game)
        stride = (0x550, 0x500)[game]
        blank = prefix.ljust(stride, b"\0")
        start = game*8192
        # The original launcher writes its own 32-byte selection block
        # on confirmation, outside both partitions. Preserve it thereafter.
        fixture[0x7f00:0x7f20] = read(SAVE+0x7f00, 32)
        if read(SAVE, 32768) != fixture:
            raise ValueError("launcher changed synthetic SRAM")
        for i, byte in enumerate(prefix):
            gba.gba_write8(0x02034000+i, byte)
        seed = bytearray(80)
        seed[6::20] = bytes([1, 1, 1, 3])
        seed[68] = 42
        growth = bytes([10]*7 + [6]*4) + (100).to_bytes(4, "little")
        for i, byte in enumerate(seed+growth):
            gba.gba_write8(0x02034040+i, byte)
        gba.gba_write(0x02034020, 0x45424d50)
        advance(8, 4)
        advance(0, 60)
        label(2, 1, "GIYGAS STRIKES BACK" if game else "EARTHBOUND BEGINNINGS")
        label(7, 10, "EMPTY")
        if retained is not None:
            label(7, 6, "EMPTY")
            label(7, 8, "SAVED")
            if read(SAVE, 32768) != fixture:
                raise ValueError("retained records changed on restart")
            press(2)
            print(f"choice {game}: fresh mGBA process retained all three rows")
            continue
        label(7, 6, "SAVED")
        label(7, 8, "EMPTY")
        press(1)
        press(16)
        label(2, 15, "COPY")
        press(1)
        press(1)
        fixture[start+2*stride:start+4*stride] = fixture[start:start+2*stride]
        label(7, 8, "SAVED")
        if read(SAVE, 32768) != fixture:
            raise ValueError("unexpected changes after Copy")
        for key in (1, 16, 16, 1):
            press(key)
        label(2, 13, "DELETE THIS FILE?")
        press(128)
        press(1)
        fixture[start:start+2*stride] = blank*2
        label(7, 6, "EMPTY")
        if read(SAVE, 32768) != fixture:
            raise ValueError("unexpected changes after Delete")

        def settings(slot, speed, sound, window):
            for copy in range(2):
                base = start + (2*slot+copy)*stride
                record = memoryview(fixture)[base:base+stride]
                record[0xe1], record[0xe2], record[0x1f8] = speed, sound, window
                parity = 0
                for i in range(32, stride, 2):
                    parity ^= int.from_bytes(record[i:i+2], "little")
                record[28:30] = (sum(record[32:]) & 65535).to_bytes(2, "little")
                record[30:32] = parity.to_bytes(2, "little")
            if read(SAVE, 32768) != fixture:
                raise ValueError(f"wrong settings or unrelated write: {game}/{slot}")

        press(1)
        label(2, 5, "TEXT SPEED")
        label(2, 9, ">")
        press(1)
        settings(0, 2, 0, 0)
        label(2, 5, "SOUND")
        press(1)
        settings(0, 2, 1, 0)
        label(2, 5, "WINDOW STYLE")
        label(4, 11, "STRAWBERRY" if game else "TUNA")
        press(2)
        settings(0, 2, 1, 1)
        for key in (2, 2):
            press(key)
        label(2, 13, "SELECT FILE")
        for key in (1, 64, 64, 1, 64, 1, 64, 1):
            press(key)
        settings(0, 3, 2, 5)
        label(2, 5, "HERO")
        for key in (8, 16, 128, 128, 1):
            press(key)
        label(2, 7, "b")
        press(2)
        fields = ["HERO", "GIRL", "FRIEND", "OTHER FRIEND"]
        fields += ["PET", "FAVORITE FOOD", "FAVORITE THING"] if game else ["FAVORITE FOOD"]
        lengths = []
        for field in fields:
            label(2, 5, field)
            length = 6 if game else (8 if field == "FAVORITE FOOD" else 5)
            lengths.append(length)
            for _ in range(length+1):
                press(1)
            label(2, 7, "b"*length+" ")
            press(8)
            if field != fields[-1]:
                for key in (16, 128, 128):
                    press(key)
        label(2, 16, "NAMES NOT SAVED")
        press(1)
        label(2, 15, "GAMEPLAY NOT PORTED")
        label(2, 7, "b"*lengths[0])
        label(16, 7, "30")
        label(20, 7, "10")
        label(21, 11, "0")
        label(12, 13, "3")
        label(26, 13, "42")
        press(2)
        label(2, 14, "A CONFIRM")
        for i, length in enumerate(lengths):
            label(19, 5+i, "b"*length+" ")
        if read(SAVE, 32768) != fixture:
            raise ValueError("naming wrote to SRAM before acceptance")
        press(2)
        for length in reversed(lengths):
            for _ in range(length+1):
                press(2)
        label(2, 5, "WINDOW STYLE")
        for key in (2, 2, 2):
            press(key)
        label(7, 6, "EMPTY")
        for key in (128, 1, 16, 16, 16, 1):
            press(key)
        label(2, 5, "TEXT SPEED")
        press(2)
        label(2, 15, "CONTINUE")
        for key in (16, 16, 16, 1, 64, 1, 128, 1, 128, 1):
            press(key)
        settings(1, 1, 2, 2)
        label(2, 13, "SELECT FILE")
        press(2)
        print(f"choice {game}: opening, copy, delete, new and occupied setup, exit passed")
    if retained is None:
        # Fresh process: carry over only the cartridge bus snapshot. No
        # machine state, EWRAM or on-disk save can supply menu contents.
        subprocess.run([sys.executable, "-m", "tools.port.check_menu_probe", "--restart"],
                       input=read(SAVE, 32768), check=True, cwd=ROOT)


if __name__ == "__main__":
    run(sys.stdin.buffer.read() if sys.argv[1:] == ["--restart"] else None)
