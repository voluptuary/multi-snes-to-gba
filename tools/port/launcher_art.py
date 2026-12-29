"""Pack local collection artwork into the native launcher's 4bpp backgrounds."""
from io import BytesIO
from os import environ
from struct import pack_into, unpack_from
from zipfile import ZipFile

from PIL import Image, ImageDraw, ImageEnhance

from tools.port.contracts import ROOT

BUILD = ROOT / "build"
OPENING = BUILD / "native/The EarthBound Collection - Opening.gba"
START_TILES, START_MAP, START_PAL = 0x6fd794, 0x709194, 0x705f94
CART_TILES, CART_MAP, CART_PAL = 0x6dd794, 0x707194, 0x705794


def start_image():
    path = BUILD / "tebc-start.jpg"
    if path.exists():
        image = Image.open(path)
    else:
        archive = ROOT / "port/tebc.zip"
        with ZipFile(archive if archive.exists() else BUILD / "tebc.zip") as z:
            image = Image.open(BytesIO(z.read("tebc-start.jpg", environ.get("TEBC_PASSWORD", "").encode())))
    if image.size != (240, 160):
        raise ValueError("tebc-start.jpg must be the native 240x160 image")
    return image.convert("RGB")


def write_palette(rom, address, colors):
    # Index zero is transparent on text backgrounds, including inside labels.
    for i, (r, g, b) in enumerate(colors, 1):
        pack_into("<H", rom, address+2*i, (r >> 3) | (g >> 3) << 5 | (b >> 3) << 10)


def tile(pixels):
    return bytes(a | (b << 4) for a, b in zip(pixels[::2], pixels[1::2]))


def splash(rom):
    image = start_image()
    # Reserve separate color ramps for the blue globe and the gold letters.
    # Collapse near-identical JPEG reds so the background stays solid.
    image.putdata([(201, 15, 16) if abs(r-201)+abs(g-15)+abs(b-16) < 30 else (r, g, b)
                   for r, g, b in image.getdata()])
    groups = [[], []]
    for y in range(20):
        for x in range(30):
            box = (8*x, 8*y, 8*x+8, 8*y+8)
            groups[16 <= x <= 19 and 2 <= y <= 6].append((x, y, image.crop(box)))
    tiles = {}
    for bank, cells in enumerate(groups):
        strip = Image.new("RGB", (8, len(cells)*8))
        for i, (_, _, block) in enumerate(cells):
            strip.paste(block, (0, i*8))
        indexed = strip.quantize(15, kmeans=2, dither=Image.Dither.NONE)
        pal = indexed.getpalette()
        rounded = [min(c+4, 255) for c in pal[:45]]
        write_palette(rom, START_PAL+bank*32, zip(rounded[::3], rounded[1::3], rounded[2::3]))
        pixels = indexed.tobytes()
        for i, (x, y, _) in enumerate(cells):
            raw = tile([v+1 for v in pixels[i*64:i*64+64]])
            n = tiles.setdefault(raw, len(tiles)+1)
            if n >= 300:
                raise ValueError("start image exceeds the original splash tile budget")
            rom[START_TILES+n*32:START_TILES+n*32+32] = raw
            pack_into("<H", rom, START_MAP+2*(32*y+x), n | bank << 12)


# Hand-hinted cap letters, one byte per column, low bit at the top.
GLYPHS = {
    "A": "7e0909097e", "B": "7f49494936", "C": "3e41414122",
    "D": "7f4141413e", "E": "7f49494941", "G": "3e41414979",
    "H": "7f0808087f", "I": "417f41", "K": "7f08142241",
    "N": "7f0608187f", "O": "3e4141413e", "R": "7f09192946",
    "S": "2649494932", "T": "01017f0101", "U": "3f4040403f",
    "Y": "0304780403", "!": "5f", " ": "00",
}


def word(draw, text, y, color, outline=False):
    letters = dict(GLYPHS)
    if text == "STRIKES BACK!":
        letters.update(E="7f494941", B="7f494936", C="3e414122", I="7f")
    columns = [bytes.fromhex(letters[c]) for c in text]
    x = (113-sum(map(len, columns))-len(columns))//2
    points = []
    for glyph in columns:
        for bits in glyph:
            points.extend((x, y+j) for j in range(7) if bits & (1 << j))
            x += 1
        x += 1
    if outline:
        for u, v in points:
            draw.rectangle((u-1, v-1, u+1, v+1), 1)
    draw.point(points, color)


def label(game):
    # Keep six shell shades and dedicate the rest to each illustration.
    common = ["201830", "484058", "706880", "a0a0b0", "e8e0d8", "fff9e7", "ffda55", "389eff"]
    accents = (["72102a", "c81730", "ff5441", "ff9934", "ca3888", "888890", "60f5d3"],
               ["17286b", "7541b4", "ef3d9c", "119b84", "96ee44", "888890", "ffba4a"])
    colors = [tuple(bytes.fromhex(c)) for c in common+accents[game]]
    palette = Image.new("P", (1, 1))
    palette.putpalette([v for rgb in [colors[0], *colors] for v in rgb])
    # Sample the helmet and shoulders from the two supplied cartridge scans.
    ref = Image.open(BUILD / ("reference.webp" if game else "cart-ref.png")).convert("RGB")
    crop = (211, 7, 328, 67) if game else (81, 6, 164, 37)
    art = ref.crop(crop).resize((24, 12) if game else (37, 15), Image.Resampling.LANCZOS)
    art = ImageEnhance.Color(art).enhance(2.0)
    art = ImageEnhance.Brightness(art).enhance(1.25)
    panel = Image.new("P", (112, 72), 1)
    d = ImageDraw.Draw(panel)
    d.rectangle((23, 2, 88, 31), 9)
    for x in range(23, 89):
        for y in range(2, 21):
            if game:
                c = [9, 9, 10, 11, 11, 13, 13, 12, 12, 9][(x//2+y)%10]
            else:
                c = [9, 10, 11, 12, 13][((y-11)*28//(abs(x-56)+1))%5]
            d.point((x, y), c)
    palette_art = art.quantize(palette=palette, dither=Image.Dither.NONE)
    panel.paste(palette_art, (44, 2) if game else (38, 2))
    if game:
        d.polygon([(51, 9), (54, 3), (57, 3), (60, 9)], 15, 1)
        d.rectangle((53, 6, 58, 7), 1)
        d.line((54, 6, 55, 6), 6)
        d.line((54, 4, 56, 4), 7)
    else:
        d.polygon([(53, 11), (56, 9), (59, 11), (56, 13)], 15, 6)
    y = 9 if game else 14
    word(d, "EARTHBOUND", y, 7, True)
    d.ellipse((62, y, 66, y+6), 8, 6)
    d.line([(63, y+2), (64, y+2), (65, y+4)], 6)
    if game:
        d.rectangle((35, 16, 76, 24), 9)
        word(d, "GIYGAS", 17, 6)
        word(d, "STRIKES BACK!", 25, 6)
    else:
        d.line((23, 22, 88, 22), 12)
        word(d, "BEGINNINGS", 24, 6)
    return panel, colors, palette


def cartridges(rom):
    # Preserve the existing shell silhouettes, map placement, palette-bank
    # dimming and swap animation. Repack the two 14x9 tile rectangles only.
    source = bytes(rom)
    tiles = {}
    for game in range(2):
        panel, colors, palette = label(game)
        base = CART_PAL + 32*(game+1)
        old = unpack_from("<16H", source, base)
        swatches = Image.new("RGB", (16, 1))
        swatches.putdata([tuple(((p >> shift) & 31)*8 for shift in (0, 5, 10)) for p in old])
        remap = swatches.quantize(palette=palette, dither=Image.Dither.NONE).tobytes()
        write_palette(rom, base, colors)
        for y in range(9):
            for x in range(14):
                pos = CART_MAP + game*2048 + y*64 + (x+5)*2
                entry, = unpack_from("<H", source, pos)
                if entry >> 10 != (game+1)*4:
                    raise ValueError("unexpected cartridge map layout")
                addr = CART_TILES + (entry & 1023)*32
                pixels = []
                for i in range(64):
                    u, v = 8*x+i%8, 8*y+i//8
                    c = (source[addr+i//2] >> (4*(i%2))) & 15
                    if 22 <= u < 90 and 1 <= v < 33:
                        pixels.append(panel.getpixel((u, v)) or 1)
                    else:
                        pixels.append((remap[c] or 1) if c else 0)
                raw = tile(pixels)
                n = tiles.setdefault(raw, 0x281+len(tiles))
                if n >= 0x3bd:
                    raise ValueError("cartridge tile overflow")
                rom[CART_TILES+n*32:CART_TILES+n*32+32] = raw
                pack_into("<H", rom, pos, n | (game+1) << 12)


def apply_art(rom):
    if len(rom) != 0x1000000 or rom[160:176] != b"EARTHBOUND  BECE":
        raise ValueError("not the native collection development image")
    splash(rom)
    cartridges(rom)


if __name__ == "__main__":
    data = bytearray(OPENING.read_bytes())
    apply_art(data)
    temp = OPENING.with_suffix(".gba.tmp")
    temp.write_bytes(data)
    temp.replace(OPENING)
