"""Build the native ARM7TDMI opening from verified HiROM data and Mother 1+2."""
from pathlib import Path
from struct import pack, unpack_from, pack_into
from subprocess import run
from zlib import crc32
from PIL import Image, ImageDraw
from selector import shell, lettering

OUT = Path("build/native")
ROM = OUT / "The EarthBound Collection - Opening.gba"
BASE = Path("build/inputs/Mother 1+2 (Japan).gba")


def tile4(pixels):
    return bytes(a | b << 4 for a, b in zip(pixels[::2], pixels[1::2]))


def launcher(rom):
    # Native screen blocks 1 and 2 are animated independently by LauncherScene.
    tiles = {}
    for game in range(2):
        cart = shell(game).resize((112, 72), Image.Resampling.NEAREST)
        rgb = cart.convert("RGB").quantize(15)
        start = 0x7057b4 + game*32
        palette = rgb.getpalette()
        for i in range(15):
            r,g,b = palette[i*3:i*3+3]
            pack_into("<H",rom,start+2+i*2,(r>>3)|(g>>3)<<5|(b>>3)<<10)
        for y in range(9):
            for x in range(24):
                tile = 0
                if 5 <= x < 19:
                    px = [(rgb.getpixel((u,v))+1 if cart.getpixel((u,v))[3] else 0)
                          for v in range(y*8,y*8+8) for u in range((x-5)*8,(x-4)*8)]
                    raw = tile4(px)
                    n = tiles.setdefault(raw,0x281+len(tiles))
                    if n >= 0x3bd:
                        raise ValueError("Cartridge tile overflow")
                    addr = 0x6dd794 + n*32
                    rom[addr:addr+32] = raw
                    tile = n | (game+1)<<12
                pack_into("<H",rom,0x707194+game*0x800+y*64+2*x,tile)
    # The prompt is part of the static checkerboard, in palette bank zero.
    prompt = Image.new("RGB",(128,16),"black")
    lettering(ImageDraw.Draw(prompt),64,7,"Which game will you play?",8,"white")
    for y in range(2):
        for x in range(16):
            raw = tile4([15 if prompt.getpixel((u,v))[0]>95 else 7
                         for v in range(y*8,y*8+8) for u in range(x*8,x*8+8)])
            addr = 0x6dd794 + ((y+1)*32+x+7)*32
            rom[addr:addr+32] = raw


def opening(image, pc):
    # $F478C0 / $F38948: read the picture pointer, both fade lengths,
    # mandatory wait, and button mask from the traced immediate operands.
    routine = image[pc:pc+160]
    def operand(i):
        if routine[i]!=0xa9:
            raise ValueError(f"Expected LDA at {pc+i:06x}")
        return unpack_from("<H",routine,i+1)[0]
    addr = (operand(19)<<16 | operand(14)) & 0x3fffff
    layout,size = unpack_from("<HH",image,addr)
    if layout or size%64 or size>0x7800 or routine[0x75]!=0x29:
        raise ValueError("Unexpected credit format")
    params = (operand(0x37),operand(0x5f),unpack_from("<H",routine,0x76)[0],operand(0x8b))
    # Convert the SNES planar pixels offline. The GBA draws BG0 in 8bpp mode.
    gfx = image[addr+0x900:addr+0x900+size]
    tiles = bytearray()
    for start in range(0,size,64):
        for row in range(8):
            planes = [gfx[start+row*2+(n//2)*16+n%2] for n in range(8)]
            for bit in reversed(range(8)):
                tiles.append(sum(((p>>bit)&1)<<n for n,p in enumerate(planes)))
    screen = bytearray()
    for entry in unpack_from("<1024H",image,addr+256):
        if (entry&1023)*64>=size:
            raise ValueError("Out-of-range tile")
        screen.extend(pack("<H",(entry&1023)|((entry>>4)&0xc00)))
    return (pack("<4H",*params)+image[addr:addr+256]+screen+tiles.ljust(0x7800,b"\0"))


def build():
    OUT.mkdir(parents=True,exist_ok=True)
    rom = bytearray(BASE.read_bytes())
    if crc32(rom)!=0x0a44569c:
        raise ValueError("Unexpected Mother 1+2 revision")
    launcher(rom)
    assets = bytearray()
    for game,crc,pc in (("ebbr",0x51bc901b,0x3478c0),("ebgsb",0xf096a9ad,0x338948)):
        image=Path("build/collection",game,"rebuilt.sfc").read_bytes()
        if crc32(image)!=crc:
            raise ValueError(f"Unexpected {game} revision")
        assets.extend(opening(image,pc))
    (OUT/"assets.bin").write_bytes(assets)
    run(["arm-none-eabi-gcc","-mcpu=arm7tdmi","-mthumb","-Os","-ffreestanding",
         "-nostdlib","-Wl,-Ttext=0x08c00000,-e,enter_game","collection/native.s",
         "collection/native.c","-lgcc","-o",OUT/"engine.elf"],check=True)
    run(["arm-none-eabi-objcopy","-O","binary",OUT/"engine.elf",OUT/"engine.bin"],check=True)
    engine=(OUT/"engine.bin").read_bytes()
    if len(engine)>0x300000 or any(x!=255 for x in rom[0xc00000:0xc00000+len(engine)]):
        raise ValueError("Native code overlaps original data")
    rom[0xc00000:0xc00000+len(engine)]=engine
    # Replace both Japanese launch branches after the stock animation finishes.
    # r0 points to the choice at 0300039C. ldr r0,[r0]; ldr r1,[pc,#4]; bx r1
    if rom[0x13750:0x13756]!=bytes.fromhex("0468002c0cd0"):
        raise ValueError("Unknown launcher handoff")
    pack_into("<4HI",rom,0x13750,0x6800,0x4901,0x4708,0x46c0,0x08c00001)
    rom[160:176]=b"EARTHBOUND  BECE"
    rom[189]=(-sum(rom[160:189])-25)&255
    ROM.write_bytes(rom)


if __name__=="__main__":
    build()
