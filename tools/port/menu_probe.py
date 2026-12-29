"""Link a development-only menu for the existing opening. No cartridge output."""
from subprocess import run

from PIL import Image, ImageDraw, ImageFont

from tools.port.contracts import ROOT

BUILD = ROOT / "build/native"


def font_header():
    font = ImageFont.truetype("DejaVuSansMono-Bold.ttf", 8)
    words = []
    for code in range(32, 127):
        tile = Image.new("1", (8, 8))
        ImageDraw.Draw(tile).text((1, -1), chr(code), fill=1, font=font)
        for y in range(8):
            for x in (0, 4):
                words.append(sum(bool(tile.getpixel((x+i, y))) << (4*i) for i in range(4)))
    (BUILD / "eb_probe_font.h").write_text(
        "static const uint16_t eb_font[] = {" + ",".join(map(str, words)) + "};\n")


def link():
    if not (BUILD / "assets.bin").is_file():
        raise FileNotFoundError("local opening assets required")
    font_header()
    run(["arm-none-eabi-gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-ffreestanding",
         "-nostdlib", "-fno-jump-tables", "-Wall", "-Wextra", "-Werror", "-Ibuild/native",
         "-Wl,-Ttext=0x08c00000,-e,enter_game,--wrap=opening", "collection/native.s",
         "collection/native.c", "port/gba/eb_menu_probe.c", "port/eb_file_menu.c",
         "port/eb_save.c", "-lgcc", "-o", BUILD/"menu-probe.elf"], cwd=ROOT, check=True)
    run(["arm-none-eabi-objcopy", "-O", "binary", BUILD/"menu-probe.elf",
         BUILD/"menu-probe.bin"], check=True)


if __name__ == "__main__":
    link()
