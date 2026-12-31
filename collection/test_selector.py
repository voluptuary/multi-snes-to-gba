"""Test menu animation, a normal (unlimited) launch and the return chord."""
from ctypes import CDLL, c_uint16, c_int16
from pathlib import Path
from subprocess import check_output
from PIL import Image, ImageChops, ImageStat


def test_selector():
    data=Path("build/The EarthBound Collection - Emulator Prototype.gba").read_bytes()
    assert len(data)<=32*1024*1024
    assert (sum(data[160:190])+25)&255==0
    assert data[4:160]==Path("build/inputs/Mother 1+2 (Japan).gba").read_bytes()[4:160]
    assert b"SRAM_V113" in data
    syms={p[2]:int(p[0],16) for line in check_output(["arm-none-eabi-nm","build/menu.elf"],
          text=True).splitlines() if len(p:=line.split())==3}
    gba=CDLL("build/test.so")
    assert not gba.gba_open(b"build/The EarthBound Collection - Emulator Prototype.gba")
    buf=(c_uint16*38400)()
    audio=(c_int16*4096)()

    def frames(keys,n):
        gba.gba_keys(keys)
        for _ in range(n):
            gba.gba_frame()

    def picture():
        gba.gba_picture(buf)
        image=Image.new("RGB",(240,160))
        image.putdata([((p>>10)*8,(p>>5&31)*8,(p&31)*8) for p in buf])
        return image

    frames(0,100)
    gba.gba_sound(audio,2048)
    frames(0,3)
    samples=gba.gba_sound(audio,2048)
    assert samples and max(map(abs,audio[:samples*2]))>100
    for slot in range(2):
        gba.gba_write8(0x0e000000+8192*slot,0x52+slot)
    for game in range(2):
        if game:
            frames(16,4)
            frames(0,50)
        chosen=picture()
        chosen.save(f"build/menu{game}.png")
        for x in (70,145):
            assert sum(chosen.getpixel((x,152)))>250
        frames(1,4)
        frames(0,120)
        assert gba.gba_read(syms["report"]+4)==game
        assert gba.gba_read(syms["test_limit"])==0
        assert gba.gba_read(syms["save"])==0x0e000000+8192*game
        for slot in range(2):
            assert gba.gba_read(0x0e000000+8192*slot)&255==0x52+slot
        assert gba.gba_read(0x4000000)&0xffef==0x404
        assert len(picture().getcolors(256) or [])>=20
        frames(0x30c,50)
        frames(0,6)
        assert gba.gba_read(0x4000000)&65535==0x403
        difference=ImageChops.difference(picture(),chosen)
        assert max(ImageStat.Stat(difference).mean)<2


if __name__=="__main__":
    test_selector()
