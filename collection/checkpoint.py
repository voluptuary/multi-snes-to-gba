"""Accelerate the long reset path by running this exact GBA build once per game."""
import ctypes as c
from pathlib import Path
from struct import pack
from subprocess import check_output
import sys

ROM = Path("build/The EarthBound Collection - Emulator Prototype.gba")
REGIONS = [(0x02000000,0x40000), (0x03000000,0x7500), (0x06014000,0x4000)]


def capture(game, symbols):
    emu = c.CDLL("build/test.so")
    if emu.gba_open(bytes(ROM)):
        raise RuntimeError("mGBA could not load the linked GBA test")

    def frames(keys, count):
        emu.gba_keys(keys)
        for _ in range(count):
            emu.gba_frame()

    frames(0, 100)
    if game:
        frames(16, 5)
        frames(0, 50)
    emu.gba_write(symbols["capture_request"], 1)
    frames(1, 5)
    report = symbols["report"]
    for _ in range(2500):
        frames(0, 10)
        if emu.gba_read(report):
            break
    if emu.gba_read(report) != 2 or emu.gba_read(report+4) != game:
        raise RuntimeError(f"Game {game} missed the opening checkpoint")
    data = bytearray(pack("<I", emu.gba_read(report+12)))
    for start, length in REGIONS:
        buf = c.create_string_buffer(length)
        emu.gba_block(start, length, buf)
        data.extend(buf.raw)
    return data


if __name__ == "__main__":
    symbols = {parts[2]: int(parts[0],16) for line in
               check_output(["arm-none-eabi-nm","build/menu.elf"],text=True).splitlines()
               if len(parts := line.split()) == 3}
    if len(sys.argv)>1:
        sys.stdout.buffer.write(capture(int(sys.argv[1]), symbols))
    else:
        rom = bytearray(ROM.read_bytes())
        pos = symbols["checkpoints"]-0x08000000
        for game in range(2):
            state = check_output([sys.executable, __file__, str(game)])
            if len(state) != 4+sum(n for _,n in REGIONS):
                raise ValueError("Bad checkpoint size")
            rom[pos:pos+len(state)] = state
            pos += len(state)
        ROM.write_bytes(rom)
