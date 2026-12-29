"""Link the existing opening with the native development file menu."""
import argparse
from subprocess import check_output, run

from tools.port.contracts import ROOT

BUILD = ROOT / "build/native"
MENU_CART = BUILD / "The EarthBound Collection - File Menu.gba"


def font_header():
    from PIL import Image, ImageDraw, ImageFont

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


def growth_data(image):
    # $D5:EA5B + 3*7, $C3:F2B1, $D5:8F49 + 3*$190 + 4*(level+1).
    level = int.from_bytes(image[0x15f637:0x15f639], "little")
    threshold = 0x158f49 + 3*400 + 4*(level+1)
    return image[0x15ea70:0x15ea77] + image[0x3f2b1:0x3f2b5] + image[threshold:threshold+4]


def prefix_header():
    from tools.port.reset_contracts import verified_images

    images = dict(verified_images())
    def table(name, offset, size):
        rows = ["{" + ",".join(map(str, images[game][offset:offset+size])) + "}"
                for game in ("ebbr", "ebgsb")]
        return f"static const uint8_t {name}[2][{size}] = {{" + ",".join(rows) + "};\n"
    growth = ["{" + ",".join(map(str, growth_data(images[g]))) + "}" for g in ("ebbr", "ebgsb")]
    (BUILD / "eb_menu_prefix.h").write_text(
        table("eb_prefix", 0x2f0591, 20) + table("eb_marker", 0x2f0ba7, 2)
        + table("eb_seed_table", 0x15f5f5, 80)
        + "static const uint8_t eb_growth[2][15] = {" + ",".join(growth) + "};\n")


def package(elf, engine):
    symbols = check_output(["arm-none-eabi-nm", elf], text=True).splitlines()
    names = {line.split()[-1] for line in symbols if line.strip()}
    if "08c00000 T enter_game" not in symbols or not {
            "__wrap_opening", "eb_menu_keys", "eb_save_startup", "eb_load_slot",
            "eb_party_init", "eb_intro_prepare"} <= names:
        raise ValueError("missing native menu handoff")
    if names & {"probe", "interpret", "mem_read", "apu_run_to", "video_write", "cart_rom", "checkpoints"}:
        raise ValueError("legacy symbols in file menu link")
    rom = bytearray((BUILD / "The EarthBound Collection - Opening.gba").read_bytes())
    old = (BUILD / "engine.bin").read_bytes()
    if (len(rom) != 0x1000000 or rom[0x13750:0x1375c] != bytes.fromhex("006801490847c0460100c008")
            or rom[0xa0:0xb0] != b"EARTHBOUND  BECE" or (sum(rom[160:190])+25) & 255):
        raise ValueError("unexpected opening image or launcher handoff")
    if (not old or not len(old) <= len(engine) <= 0x300000 or
            rom[0xc00000:0xc00000+len(engine)] != old.ljust(len(engine), b"\xff")):
        raise ValueError("opening link mismatch or insufficient space")
    rom[0xc00000:0xc00000+len(engine)] = engine
    temp = MENU_CART.with_suffix(".gba.tmp")
    temp.write_bytes(rom)
    temp.replace(MENU_CART)
    print(MENU_CART)


def link(cart=False):
    if not (BUILD / "assets.bin").is_file():
        raise FileNotFoundError("local opening assets required")
    font_header()
    name = "menu-cart" if cart else "menu-probe"
    elf, binary = BUILD / (name+".elf"), BUILD / (name+".bin")
    if cart:
        prefix_header()
    run(["arm-none-eabi-gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-ffreestanding",
         *(["-DEB_MENU_CART"] if cart else []),
         "-nostdlib", "-fno-jump-tables", "-Wall", "-Wextra", "-Werror", "-Ibuild/native",
         "-Wl,-Ttext=0x08c00000,-e,enter_game,--wrap=opening", "collection/native.s",
         "collection/native.c", "port/gba/eb_menu_probe.c", "port/eb_file_menu.c",
         "port/eb_save.c", "port/eb_party.c", "port/eb_intro.c", "-lgcc", "-o", elf],
        cwd=ROOT, check=True)
    run(["arm-none-eabi-objcopy", "-O", "binary", elf, binary], check=True)
    if cart:
        package(elf, binary.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cart", action="store_true")
    link(parser.parse_args().cart)
