"""Record mGBA frames for renderer debugging. Arguments: game number and frame count."""
from ctypes import CDLL, c_uint16
from pathlib import Path
from subprocess import check_output
from sys import argv
from PIL import Image


def inspect(game, duration):
    symbols = {a[2]:int(a[0],16) for line in check_output(
        ["arm-none-eabi-nm","build/menu.elf"],text=True).splitlines()
        if len(a:=line.split())==3}
    gba=CDLL("build/test.so")
    assert not gba.gba_open(b"build/The EarthBound Collection - Emulator Prototype.gba")
    folder=Path("build",f"run{game}")
    folder.mkdir(exist_ok=True)

    def frames(keys,count):
        gba.gba_keys(keys)
        for _ in range(count):
            gba.gba_frame()

    def read(name,n=0):
        return gba.gba_read(symbols[name]+4*n)&0xffffffff

    frames(0,100)
    gba.gba_write(symbols["test_limit"], 20000000)
    if game:
        frames(16,5)
        frames(0,50)
    frames(1,5)
    frames(0,50)
    buf=(c_uint16*38400)()
    hashes=set()
    for j in range(0,duration,60):
        frames((1,0,8,0)[j//300%4],60)
        gba.gba_picture(buf)
        key=hash(bytes(buf))
        if key not in hashes or read("report")==1:
            hashes.add(key)
            image=Image.new("RGB",(240,160))
            image.putdata([((p>>10)*8,(p>>5&31)*8,(p&31)*8) for p in buf])
            image.save(folder/f"{j:06}.png")
            print(j,read("report",3),f'{read("report",2):06X}',
                  "mode",read("video_regs",1)>>8&7,"layers",hex(read("video_regs",11)&0xffff),
                  "colors",len(set(buf)),flush=True)
        if read("report")==1:
            break
    print("Stop",read("report"),read("report",3),hex(read("report",2)),hex(read("report",4)))


if __name__=="__main__":
    inspect(int(argv[1]), int(argv[2]))
