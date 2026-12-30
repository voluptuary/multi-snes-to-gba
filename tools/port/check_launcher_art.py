"""Check launcher art and a standalone new game through the upstairs return."""
from ctypes import CDLL, c_uint8
from zlib import crc32

from PIL import Image, ImageChops, ImageStat

from tools.port.launcher_art import BUILD, credits_image, label, question, start_image
from tools.port.menu_probe import MENU_CART
from tools.port.fidelity import Fidelity, picture
from tools.port.menu_art import suggestions, verified_images
from tools.port.scene_checks import Playback


def main(checks, images, cartridge=MENU_CART):
    rom = cartridge.read_bytes()
    linked = MENU_CART.with_name("menu-cart.bin").read_bytes()
    if (rom[:4] != linked[:4] or rom[192:] != linked[192:].ljust(len(rom)-192, b"\xff")
            or rom[160:178] != b"EARTHBOUND  BECE00" or (sum(rom[160:190])+25) & 255):
        raise ValueError("unexpected header, foreign program or non-erased padding")
    gba = CDLL(str(BUILD / "test.so"))
    if gba.gba_open(bytes(cartridge)):
        raise RuntimeError("could not open the standalone development cartridge")

    playback = Playback(gba, checks)
    advance = playback.advance

    def press(key):
        advance(key, 3)
        advance(0, 6)

    def save_bytes():
        data = (c_uint8 * 32768)()
        gba.gba_block(0x0e000000, len(data), data)
        return bytes(data)

    def capture(frames, keys=0):
        advance(keys, frames)
        return picture(gba)

    def defaults(fields):
        press(8)
        advance(0, 40)
        for _ in range(4):  # first empty slot and default settings
            press(1)
        for _ in fields:
            for key in (64, 1, 8):  # Up, Don't Care, accept
                press(key)

    mark = capture(60)
    if crc32(mark.tobytes()) != 0x1f6804a0:
        raise ValueError("Nintendo splash missing")
    black = Image.new("RGB", (240, 160))
    checks.check("card-transition", 147, capture(87), black)
    credits = capture(68)
    checks.check("credits", 215, credits, credits_image())
    checks.check("card-transition", 292, capture(77), black)
    title = capture(68)
    errors = ImageStat.Stat(ImageChops.difference(title, start_image()))
    if max(errors.mean) > 6 or max(errors.rms) > 14:
        raise ValueError(f"unexpected splash colors: {errors.mean}, {errors.rms}")
    preview = Image.new("RGB", (1200, 160))
    for i, image in enumerate((mark, credits, title)):
        preview.paste(image, (240*i, 0))
    checks.check("card-transition", 437, capture(77), black)
    for game in range(2):
        if game:
            # RGB pixels over the original localized selector's complete
            # swap, including the delay, overlap and priority exchange.
            swap = b"".join(capture(1, 64 if i < 3 else 0).tobytes() for i in range(18))
            if crc32(swap) != 0x0e6d860e:
                raise ValueError("selector swap changed")
        screen = capture(62 if game else 83)
        prompt = question()
        for x in (0, 143):
            for y in (0, 15):
                if screen.getpixel((48+x, 8+y)) == (64, 48, 48):
                    raise ValueError("square prompt corner")
        inks = {1: (64, 48, 48), 4: (128, 64, 64), 5: (96, 88, 96),
                11: (208, 104, 96), 15: (232, 232, 232)}
        for y in range(16):
            for x in range(144):
                expected = inks[prompt.getpixel((x, y))]
                if screen.getpixel((48+x, 8+y)) != expected:
                    raise ValueError(f"choice {game}: wrong prompt pixel at {x},{y}")
        panel, colors, _ = label(game)
        for y in range(1, 62):
            index = 14 if y < 3 else {0: 3, 1: 5}.get((y-13) % 12, 4)
            expected = tuple(c & 248 for c in colors[index-1])
            for left in (3, 95):
                for x in range(left, left+14):
                    if screen.getpixel((72+x, 72+y)) != expected:
                        raise ValueError(f"choice {game}: uneven side rib at {x},{y}")
        for y in range(1, 33):
            for x in range(22, 90):
                index = panel.getpixel((x, y)) or 1
                expected = tuple(c & 248 for c in colors[index-1])
                if screen.getpixel((72+x, 72+y)) != expected:
                    raise ValueError(f"choice {game}: wrong selected label pixel at {x},{y}")
        preview.paste(screen, (240*(game+3), 0))
        if not game:
            # Standalone EBBR button-only replay before the EBGSB swap.
            press(1)
            checks.select("ebbr")
            playback.title()
            fields = (0, 1, 2, 3, 5)
            defaults(fields)
            before = save_bytes()
            playback.beginnings_roll()
            if save_bytes() != before:
                raise ValueError("standalone new game changed SRAM after review")
            press(2)  # preview -> review
            press(2)  # review -> last name
            names = suggestions("ebbr", images["ebbr"])
            for field in reversed(fields):
                value = bytes(names[field*70:field*70+10]).rstrip(b"\0")
                for _ in range(len(value)+1):
                    press(2)
            for _ in range(4):  # window, sound, speed, files
                press(2)
            if picture(gba).tobytes() != screen.tobytes():
                raise ValueError("Beginnings did not return to the first cartridge")
            ebbr_save = save_bytes()[:8192]
            print("mGBA: standalone EBBR title, roll, bedroom, unchanged review SRAM and selector return verified")
    path = MENU_CART.with_name("launcher-preview.png")
    preview.crop((720, 0, 1200, 160)).save(path.with_name("selection.png"))
    preview.resize((2400, 320), Image.Resampling.NEAREST).save(path)
    print(f"mGBA: automatic Nintendo, credits, splash and both selections verified; {path}")

    # The second cartridge is selected. Unlike menu-probe-check, use
    # only buttons: no overlay, injected menu state or synthetic records.
    press(1)
    checks.select("ebgsb")
    checks.check("giygas-title", 0, capture(20), "giygas-title-0.png")
    defaults(range(7))
    before = save_bytes()
    if before[:8192] != ebbr_save:
        raise ValueError("Giygas setup modified the Beginnings partition")
    playback.onett()
    playback.bedroom_walk()
    if save_bytes() != before:
        raise ValueError("standalone bedroom walk changed SRAM")
    # Branch again from a fresh review confirmation. Never inject a save
    # state, teleport the player or search for the nearest matching frame.
    press(2)  # bedroom -> party preview
    advance(0, 12)
    press(2)  # preview -> review
    playback.onett()
    playback.upstairs()
    if save_bytes() != before:
        raise ValueError("standalone new game changed SRAM after review")
    print("mGBA: standalone EBGSB title, bedroom, landing, return and unchanged SRAM verified")
    checks.verify_coverage()


if __name__ == "__main__":
    images = dict(verified_images())
    with Fidelity(MENU_CART, images.items()) as checks:
        main(checks, images)
