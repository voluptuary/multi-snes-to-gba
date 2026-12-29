"""Check launcher art and a standalone new game through the upstairs return."""
from ctypes import CDLL, c_uint8, c_uint16

from PIL import Image, ImageChops, ImageStat

from tools.port.launcher_art import BUILD, OPENING, apply_art, label, question, start_image
from tools.port.menu_probe import MENU_CART


def main():
    original = OPENING.read_bytes()
    repacked = bytearray(original)
    apply_art(repacked)
    if repacked != original or MENU_CART.read_bytes()[:0xc00000] != original[:0xc00000]:
        raise ValueError("art conversion was not stable across builds")
    gba = CDLL(str(BUILD / "test.so"))
    if gba.gba_open(bytes(MENU_CART)):
        raise RuntimeError("could not open the standalone development cartridge")

    def advance(frames, keys=0):
        gba.gba_keys(keys)
        for _ in range(frames):
            gba.gba_frame()

    def capture(frames, keys=0):
        advance(frames, keys)
        pixels = (c_uint16 * 38400)()
        gba.gba_picture(pixels)
        image = Image.new("RGB", (240, 160))
        image.putdata([((p >> 10)*8, (p >> 5 & 31)*8, (p & 31)*8) for p in pixels])
        return image

    title = capture(260)
    errors = ImageStat.Stat(ImageChops.difference(title, start_image()))
    if max(errors.mean) > 6 or max(errors.rms) > 14:
        raise ValueError(f"unexpected splash colors: {errors.mean}, {errors.rms}")
    preview = Image.new("RGB", (720, 160))
    preview.paste(title)
    for game in range(2):
        if game:
            capture(3, 64)
        screen = capture(77 if game else 260)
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
        preview.paste(screen, (240*(game+1), 0))
    path = OPENING.with_name("launcher-preview.png")
    preview.crop((240, 0, 720, 160)).save(path.with_name("selection.png"))
    preview.resize((1440, 320), Image.Resampling.NEAREST).save(path)
    print(f"mGBA: splash, prompt, side ribs and both selected labels verified; {path}")

    # The second cartridge is selected. Unlike menu-probe-check, use
    # only buttons: no overlay, injected menu state or synthetic records.
    def press(key):
        advance(3, key)
        advance(6)

    def save_bytes():
        data = (c_uint8 * 32768)()
        gba.gba_block(0x0e000000, len(data), data)
        return bytes(data)

    def compare(screen, reference):
        with Image.open(MENU_CART.with_name(reference)) as source:
            expected = source.convert("RGB").point(lambda c: c & 248)
        diff = ImageChops.difference(screen, expected).getbbox()
        if diff:
            raise ValueError(f"standalone cartridge: {reference} mismatch in {diff}")

    press(1)
    advance(292)
    press(8)  # dismiss credits
    compare(capture(62), "giygas-title-0.png")
    press(8)
    advance(40)
    for _ in range(4):  # first empty slot and default settings
        press(1)
    for _ in range(7):
        for key in (64, 1, 8):  # Up, Don't Care, accept
            press(key)
    before = save_bytes()
    press(1)
    compare(capture(3880), "onett-ref-3950.png")
    advance(130, 32)
    compare(capture(171), "door-ref-300.png")
    advance(4, 16)
    compare(capture(140), "door-ref-444.png")
    if save_bytes() != before:
        raise ValueError("standalone new game changed SRAM after review")
    print("mGBA: standalone EBGSB title, bedroom, landing, return and unchanged SRAM verified")


if __name__ == "__main__":
    main()
