"""Link a standalone cartridge from the two verified US EarthBound builds."""
import argparse
from subprocess import check_output, run

from tools.port.contracts import ROOT

BUILD = ROOT / "build/native"
MENU_CART = BUILD / "The EarthBound Collection - File Menu.gba"
PROBE_CART = BUILD / "menu-probe.gba"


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


def package(elf, engine, logo, output):
    symbols = check_output(["arm-none-eabi-nm", elf], text=True).splitlines()
    names = {line.split()[-1] for line in symbols if line.strip()}
    if "08000000 T _start" not in symbols or not {
            "main", "eb_open_game", "eb_menu_keys", "eb_save_startup", "eb_load_slot",
            "eb_party_init", "eb_intro_prepare", "eb_intro_video", "eb_intro_scroll"} <= names:
        raise ValueError("missing native menu handoff")
    if names & {"opening", "pictures", "probe", "interpret", "mem_read", "apu_run_to", "video_write", "cart_rom", "checkpoints"}:
        raise ValueError("legacy symbols in file menu link")
    if not 192 < len(engine) <= 0x2000000 or engine[0xb2] != 0x96 or len(logo) != 156:
        raise ValueError("invalid GBA link or boot header")
    # No donor program or unused SNES ROM. Only linked native code and
    # converted resources, with a standard GBA header and erased padding.
    rom = bytearray(engine.ljust(1 << (len(engine)-1).bit_length(), b"\xff"))
    rom[4:160] = logo
    rom[160:178] = b"EARTHBOUND  BECE00"
    rom[189] = -(sum(rom[160:189])+25) & 255
    temp = output.with_suffix(".gba.tmp")
    temp.write_bytes(rom)
    temp.replace(output)
    print(output, len(rom), "bytes")


def link(cart=False):
    from tools.port.launcher_art import launcher_header
    from tools.port.menu_art import menu_header
    logo = launcher_header()
    menu_header(BUILD / "eb_menu_art.h")
    name = "menu-cart" if cart else "menu-probe"
    elf, binary = BUILD / (name+".elf"), BUILD / (name+".bin")
    if cart:
        prefix_header()
    run(["arm-none-eabi-gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-ffreestanding",
         *(["-DEB_MENU_CART"] if cart else []),
         "-nostdlib", "-fno-jump-tables", "-Wall", "-Wextra", "-Werror", "-Ibuild/native",
         "-Wl,-T,port/gba/gba.ld", "port/gba/crt0.s", "port/gba/eb_launcher.c",
         "port/gba/eb_menu_probe.c", "port/eb_file_menu.c",
         "port/eb_save.c", "port/eb_party.c", "port/eb_intro.c", "port/gba/eb_intro_video.c",
         "-lgcc", "-o", elf],
        cwd=ROOT, check=True)
    run(["arm-none-eabi-objcopy", "-O", "binary", elf, binary], check=True)
    package(elf, binary.read_bytes(), logo, MENU_CART if cart else PROBE_CART)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cart", action="store_true")
    link(parser.parse_args().cart)
