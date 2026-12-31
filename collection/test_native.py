"""Exercise the native launcher handoff without the prototype runtime."""
from ctypes import CDLL, c_uint16
from subprocess import check_output
from PIL import Image
from native import ROM, OUT


def test_native():
    symbols = check_output(["arm-none-eabi-nm", OUT/"engine.elf"], text=True)
    names = {line.split()[-1] for line in symbols.splitlines() if line.strip()}
    assert {"enter_game", "opening", "update_pad"} <= names
    assert not names.intersection({"probe", "interpret", "mem_read", "apu_run_to",
                                   "video_write", "cart_rom", "checkpoints"})
    assert "08c00000 T enter_game" in symbols
    data = ROM.read_bytes()
    assert (sum(data[160:190])+25)&255 == 0
    gba = CDLL("build/test.so")
    assert gba.gba_open(bytes(ROM)) == 0

    def advance(keys, count):
        gba.gba_keys(keys)
        for _ in range(count):
            gba.gba_frame()

    def screenshot(name):
        buf = (c_uint16*38400)()
        gba.gba_picture(buf)
        image = Image.new("RGB", (240,160))
        image.putdata([((p>>10)*8,(p>>5&31)*8,(p&31)*8) for p in buf])
        image.save(OUT/name)
        return bytes(buf)

    seen = set()
    for game in range(2):
        advance(0,520)
        if game:
            advance(64,3)
            advance(0,70)
        assert gba.gba_read(0x4000000)&65535 == 0x1700
        screenshot(f"menu{game}.png")
        advance(1,3)
        advance(0,140)
        assert gba.gba_read(0x4000000)&65535 == 0x100
        assert gba.gba_read(0x300039c) == game
        assert gba.gba_read(0x4000008)&65535 == 0x1080
        picture = screenshot(f"credits{game}.png")
        assert picture not in seen and len(set(picture))>20
        seen.add(picture)
        advance(0,150)
        advance(8,4)
        advance(0,50)
        assert gba.gba_read(0x30012d0)==0x80137a5
        print(f"Native choice {game}: credits and return passed")


if __name__=="__main__":
    test_native()
