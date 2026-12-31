"""Run from repo root with Python 3, Pillow, DejaVu Sans and GNU Arm binutils."""
from pathlib import Path
import os
from random import Random
from struct import pack
from subprocess import run
from PIL import Image, ImageDraw, ImageFont
from selector import selector, intro
from index import write_index

titles = ["EarthBound Beginnings", "EarthBound: Giygas Strikes Back"]
build = Path("build")
build.mkdir(exist_ok=True)


def screen(selected, details):
    image = Image.new("RGB", (240, 160), "#141134")
    pen = ImageDraw.Draw(image)
    rng = Random(14)
    for _ in range(115):
        pen.point((rng.randrange(240), rng.randrange(160)), "#827edd")

    def text(y, label, size, color="white"):
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", size)
        pen.text((120, y), label, font=font, anchor="mm", fill=color)

    text(11, "T H E", 9, "#68efdf")
    text(31, "EarthBound", 27, "#ffbf68")
    text(52, "C O L L E C T I O N", 11, "#68efdf")
    if selected == 2:
        text(69, "R + A = X       R + B = Y", 11)
        for i, label in enumerate(("B", "Y", "Select", "Start", "Up", "Down",
                                   "Left", "Right", "A", "X", "L", "R")):
            pen.text((20 + 40*(i%6), 86 + 26*(i//6)), label,
                     font=ImageFont.truetype("DejaVuSans-Bold.ttf", 10),
                     anchor="mm", fill="white")
        text(146, "Start + Select   Back", 10)
    elif details:
        text(75, titles[selected], 11)
        text(96, "Execution stopped", 11, "#ffbf68")
        text(113, "BLOCK PC                 FAULT", 8, "#adf8ed")
        text(146, "B   Back", 10)
    return pixels(image)


def pixels(image):
    return b"".join(pack("<H", (r >> 3) | (g >> 3) << 5 | (b >> 3) << 10)
                    for r, g, b in image.getdata())


with (build / "screens.bin").open("wb") as out:
    for game, title in enumerate(titles):
        artwork = selector(game)
        artwork.resize((720,480), Image.Resampling.NEAREST).save(build/f"selector{game}.png")
        out.write(pixels(artwork))
    for game in range(2):
        out.write(screen(game, True))
    out.write(screen(2, False))
    for game, title in enumerate(titles):
        out.write(pixels(selector(game, loading=True)))

with (build / "motion.bin").open("wb") as out:
    logo = intro()
    logo.save(build/"intro.png")
    frames = [selector(g, phase) for g in range(2) for phase in (0,1,3,6,10,14,17,19)]
    for image in frames + [logo]:
        frame = image.quantize(256)
        palette = Image.new("RGB",(256,1))
        palette.frombytes(bytes(frame.getpalette()).ljust(768,b"\0"))
        out.write(pixels(palette))
        out.write(frame.tobytes())


def arm(tool, *args):
    env = os.environ.copy()
    if "ARM_C_INCLUDE_PATH" in env:
        env["C_INCLUDE_PATH"] = env["ARM_C_INCLUDE_PATH"]
    run(["arm-none-eabi-" + tool, *args], check=True, env=env)


arm("as", "-mcpu=arm7tdmi", "port/gba/crt0.s", "collection/menu.s", "-o", "build/menu.o")
write_index()
arm("gcc", "-mcpu=arm7tdmi", "-mthumb", "-Iport/core", "-DPORT_GBA", "-c",
    "build/collection/index.c", "-o", "build/index.o")
for unit in ("collection/probe", "collection/motion", "port/core/spc700", "port/core/dsp"):
    flags = ["-DDSP_BUFFER=512"]
    if not os.getenv("COLLECTION_DSP"):
        flags.append("-DPORT_NO_DSP")
    prefix = "fast_" if Path(unit).name in ("probe","spc700") else ""
    arm("gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-ffreestanding", "-DPORT_GBA", *flags,
        "-Iport/core", "-c", unit+".c", "-o", "build/"+prefix+Path(unit).name+".o")
arm("gcc", "-mcpu=arm7tdmi", "-marm", "-Os", "-ffreestanding", "-DPORT_GBA",
    "-Iport/core", "-c", "collection/scanline.c", "-o", "build/scanline.o")
arm("gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-ffreestanding", "-DPORT_GBA",
    "-DCOLLECTION_CART", "-c", "port/gba/cart.c", "-o", "build/fast_cart.o")
arm("gcc", "-mcpu=arm7tdmi", "-mthumb", "-nostdlib", "-T", "port/gba/gba.ld",
    "build/menu.o", "build/fast_probe.o", "build/motion.o", "build/fast_spc700.o", "build/dsp.o",
    "build/index.o", "build/scanline.o", "build/fast_cart.o",
    "@build/collection/objects", "-lgcc", "-o", "build/menu.elf")
rom = build / "The EarthBound Collection - Emulator Prototype.gba"
arm("objcopy", "-O", "binary", "build/menu.elf", rom)
data = bytearray(rom.read_bytes())
data[4:160] = (build/"inputs/Mother 1+2 (Japan).gba").read_bytes()[4:160]
data[0xa0:0xac] = b"EARTHBOUND  "
data[0xac:0xb0] = b"BECE"
data[0xbd] = (-sum(data[0xa0:0xbd]) - 25) & 255
rom.write_bytes(data)
