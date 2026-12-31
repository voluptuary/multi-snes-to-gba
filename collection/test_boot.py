"""Smoke-test both menu choices with the repository's mGBA harness."""
from ctypes import CDLL, c_uint16, c_uint32
from PIL import Image
from subprocess import check_output


def test_boot():
    symbols = check_output(["arm-none-eabi-nm", "build/menu.elf"], text=True)
    address = next(int(line.split()[0], 16) for line in symbols.splitlines()
                   if line.endswith(" report"))
    limit = next(int(line.split()[0], 16) for line in symbols.splitlines()
                 if line.endswith(" test_limit"))
    gba = CDLL("build/test.so")
    gba.gba_read.restype = c_uint32
    assert gba.gba_open(b"build/The EarthBound Collection - Emulator Prototype.gba") == 0

    def frames(keys, n):
        gba.gba_keys(keys)
        for _ in range(n):
            gba.gba_frame()

    frames(0, 100)
    gba.gba_write(limit, 3000000)
    frames(4, 6)
    for keys, expected in [(0,0), (1,0x80), (2,0x8000), (4,0x2000), (8,0x1000),
                           (16,0x100), (32,0x200), (64,0x800), (128,0x400),
                           (256,0x10), (512,0x20), (257,0x40), (258,0x4000),
                           (259+64,0x4840)]:
        frames(keys, 2)
        for i in range(12):
            pixel = (95 + (i//6)*26)*240 + (i%6)*40 + 6
            color = gba.gba_read(0x06000000 + pixel*2) & 65535
            assert color == (0x73ad if expected & (0x8000 >> i) else 0x34c7), (keys, i)
    frames(12, 6)
    frames(0, 6)
    for game in range(2):
        if game:
            frames(2, 6)
            frames(0, 6)
            frames(16, 6)
            frames(0, 50)
        frames(1, 5)
        frames(0, 24)
        best = 0
        after = 0
        snapshots = 0
        for _ in range(6000):
            if best>=720:
                after += 1
            frames(1 if 0<after<=800 else 0, 10)
            if gba.gba_read(0x4000000)&0xffef == 0x404 and best < 720:
                buf = (c_uint16 * 38400)()
                gba.gba_picture(buf)
                unique = set(buf)
                colors = max((p>>10)+(p>>5&31)+(p&31) for p in unique)*8 if len(unique)>=30 else 0
                if colors > best:
                    best = colors
                    image = Image.new("RGB", (240,160))
                    image.putdata([((p>>10)*8, (p>>5&31)*8, (p&31)*8) for p in buf])
                    image.save(f"build/opening{game}.png")
            if after>800 and after%20==0 and snapshots<12:
                buf = (c_uint16 * 38400)()
                gba.gba_picture(buf)
                if len(set(buf))>4:
                    image = Image.new("RGB",(240,160))
                    image.putdata([((p>>10)*8,(p>>5&31)*8,(p&31)*8) for p in buf])
                    image.save(f"build/after{game}-{snapshots}.png")
                    snapshots+=1
            if gba.gba_read(address) == 1 and gba.gba_read(address+4) == game:
                break
        done, selected, pc, count, fault = [gba.gba_read(address + 4*i) for i in range(5)]
        print(selected, done, count, f"PC ${pc:06X} fault ${fault:06X}")
        print("Last DMA:", *(hex(gba.gba_read(address+4*i)) for i in range(5,8)))
        assert done == 1 and selected == game
        frames(0,6)
        assert best >= 720, best
        assert not fault and count == 2999999, (pc, fault, count)


if __name__ == "__main__":
    test_boot()
