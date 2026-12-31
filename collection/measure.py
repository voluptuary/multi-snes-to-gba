"""Collect a statistical ARM profile over a scripted playthrough."""
from bisect import bisect_right
from collections import Counter
from ctypes import CDLL
from subprocess import check_output
import sys


def run(game, frames):
    rows=check_output(["arm-none-eabi-nm","-n","build/menu.elf"],text=True)
    syms=[(int(p[0],16),p[2]) for line in rows.splitlines() if len(p:=line.split())==3]
    starts=[a for a,_ in syms]
    addr={name:a for a,name in syms}
    gba=CDLL("build/profile.so")
    assert not gba.gba_open(b"build/The EarthBound Collection - Emulator Prototype.gba")

    def play(keys,n):
        gba.gba_keys(keys)
        for _ in range(n):
            gba.gba_frame()

    play(0,100)
    gba.gba_write(addr["test_limit"], 50000000)
    if game:
        play(16,5)
        play(0,50)
    play(1,5)
    play(0,50)
    counts=Counter()
    for frame in range(frames):
        play((1,0,8,0)[frame//300%4],1)
        pc=gba.sample_pc()
        name="BIOS" if pc<0x4000 else syms[bisect_right(starts,pc)-1][1]
        if name.startswith("b") and len(name)==21:
            name="compiled blocks"
        counts[name]+=1
        if (frame+1)%5000==0 or gba.gba_read(addr["report"])==1:
            print(frame+1,hex(gba.gba_read(addr["report"]+8)),gba.gba_read(addr["report"]+12),
                  counts.most_common(8),flush=True)
            counts.clear()
        if gba.gba_read(addr["report"])==1:
            break


if __name__=="__main__":
    run(int(sys.argv[1]),int(sys.argv[2]))
