"""Convert only Mother 1+2 selector art, not its program or cartridge."""
from io import BytesIO
from os import environ
from struct import pack_into, unpack_from
from zipfile import ZipFile
from zlib import crc32

from PIL import Image, ImageDraw

from tools.port.contracts import ROOT

BUILD = ROOT / "build"
OUT = BUILD / "native"
# Local scratch layouts, not offsets in the output cartridge.
START_TILES, START_MAP, START_PAL = 0, 0x8000, 0x8800
CART_TILES, CART_MAP, CART_PAL = 0, 0x8800, 0x9800


def selector_assets():
    # Import just the BIOS header field and two static tile layers once.
    # Subsequent builds also work without a Japanese cartridge present.
    cache = OUT / "selector-art.bin"
    slices = ((4, 156), (0x6e5794, 82*32), (0x708194, 2048), (0x705994, 32),
              (0x6dd794, 641*32), (0x706194, 2048), (0x705794, 32))
    if not cache.exists():
        source = (BUILD / "inputs/Mother 1+2 (Japan).gba").read_bytes()
        if crc32(source) != 0x0a44569c:
            raise ValueError("wrong selector artwork revision")
        data = b"".join(source[start:start+size] for start, size in slices)
        cache.write_bytes(data)
    data = cache.read_bytes()
    if len(data) != sum(size for _, size in slices) or crc32(data) != 0x80198ff0:
        raise ValueError("bad selector artwork cache")
    pos = 0
    for _, size in slices:
        yield data[pos:pos+size]
        pos += size


def credits_image():
    with Image.open(ROOT / "port/credits.png") as im:
        if im.size != (240, 160):
            raise ValueError("credits.png must be 240x160")
        return im.convert("RGB")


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


def question():
    # Nine-pixel mixed case, two rows for descenders. No fractional
    # bearings or antialias threshold at the native display resolution.
    rows = {
        "W": "1000001 1000001 1000001 1001001 1001001 1001001 1010101 1010101 0100010",
        "h": "10000 10000 10000 10110 11001 10001 10001 10001 10001",
        "i": "1 0 0 1 1 1 1 1 1",
        "c": "01110 10001 10000 10000 10001 01110",
        "g": "01111 10001 10001 10001 10011 01101 00001 01110",
        "a": "01110 00001 01111 10001 10011 01101",
        "m": "1011010 1101101 1001001 1001001 1001001 1001001",
        "e": "01110 10001 11111 10000 10001 01110",
        "w": "10001 10001 10101 10101 10101 01010",
        "l": "1 1 1 1 1 1 1 1 1",
        "y": "10001 10001 10001 10001 10011 01101 00001 01110",
        "o": "01110 10001 10001 10001 10001 01110",
        "u": "10001 10001 10001 10001 10011 01101",
        "p": "10110 11001 10001 10001 11001 10110 10000 10000",
        "?": "01110 10001 00001 00010 00100 00100 00000 00100 00100",
        " ": "000",
    }
    glyphs = [rows[c].split() for c in "Which game will you play?"]
    # The prompt shares tiles with the checkerboard. Restore the four
    # underlying corner colors before drawing the rounded bar.
    image = Image.new("P", (144, 16))
    for x, y, color in ((0, 0, 15), (72, 0, 5), (0, 8, 11), (72, 8, 4)):
        image.paste(color, (x, y, x+72, y+8))
    ImageDraw.Draw(image).rounded_rectangle((0, 0, 143, 15), radius=7, fill=1)
    x = (145-sum(len(g[0])+1 for g in glyphs))//2
    for glyph in glyphs:
        for y, row in enumerate(glyph, 2 if len(glyph) == 9 else 5):
            for i, bit in enumerate(row):
                if bit == "1":
                    image.putpixel((x+i, y), 15)
        x += len(glyph[0])+1
    return image


def prompt(rom):
    image = question()
    for y in range(2):
        for x in range(18):
            block = image.crop((8*x, 8*y, 8*x+8, 8*y+8))
            addr = CART_TILES + ((y+1)*32+x+6)*32
            rom[addr:addr+32] = tile(list(block.getdata()))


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
    panel = Image.new("P", (112, 72), 1)
    d = ImageDraw.Draw(panel)
    top = 1 if game else 2
    d.rectangle((23, top, 88, 31), 9)
    # Pixel-hint the scans' radiating artwork and helmet silhouettes.
    # A continuous burst behind the crest avoids rectangular crop seams.
    for side in (-1, 1):
        def ray(points, ink):
            d.polygon([(56+side*u-(side == 1), v) for u, v in points], ink)
        ray([(0, 14), (6, top), (14, top)], 10 if game else 12)
        ray([(0, 14), (15, top), (24, top)], 11)
        ray([(0, 14), (24, top), (32, top), (32, 5)], 13 if game else 10)
        ray([(0, 14), (32, 6), (32, 10)], 12)
        ray([(0, 14), (32, 11), (32, 15)], 10 if game else 11)
        ray([(0, 14), (32, 17), (32, 20)], 11 if game else 12)
        ray([(0, 14), (32, 21), (32, 23), (22, 20)], 12 if game else 10)
    if game:
        # Keep warm highlights on the helmet, not in the rays behind it.
        # The scan's three spikes and dark visor have just seven rows
        # before the title outline. Leave sky between the spike tips.
        d.polygon([(44, 8), (46, 4), (49, 7), (52, 6),
                   (59, 6), (62, 7), (65, 4), (67, 8)], 15)
        crest = (
            ".......YY.......",
            "G.....GWWG.....G",
            ".YG..GYYYYG..GY.",
            "..YYGYYWWYYGYY..",
            "...GYKKKKKKYG...",
            "...GKWBBBBKKG...",
            "..GYKKKKKKKKYG..",
        )
        ink = {"G": 15, "Y": 7, "W": 6, "K": 1, "B": 8}
        for y, row in enumerate(crest, 1):
            for x, pixel in enumerate(row, 48):
                if pixel != ".":
                    d.point((x, y), ink[pixel])
    else:
        for side in (-1, 1):
            x = 56+side*11
            d.ellipse((x-6, 7, x+6, 18), 10, 9)
            d.arc((x-5, 8, x+5, 16), 190, 315, 11)
        d.polygon([(46, 14), (51, 5), (54, 2), (58, 2), (61, 5), (66, 14)], 10, 9)
        d.line([(51, 8), (54, 3), (57, 3)], 11)
        d.polygon([(51, 10), (56, 7), (61, 10), (56, 13)], 15, 6)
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
    from tools.port.cartridge_shell import shell
    tiles = {}
    for game in range(2):
        panel, colors, palette = label(game)
        base = CART_PAL + 32*(game+1)
        cart = shell(game).resize((112, 72), Image.Resampling.NEAREST)
        indexed = cart.convert("RGB").quantize(15)
        pal = indexed.getpalette()
        swatches = Image.new("RGB", (16, 1))
        swatches.putdata([tuple(c & 248 for c in pal[i:i+3]) for i in range(0, 45, 3)])
        remap = swatches.quantize(palette=palette, dither=Image.Dither.NONE).tobytes()
        write_palette(rom, base, colors)
        for y in range(9):
            for x in range(14):
                pos = CART_MAP + game*2048 + y*64 + (x+5)*2
                pixels = []
                for i in range(64):
                    u, v = 8*x+i%8, 8*y+i//8
                    if 22 <= u < 90 and 1 <= v < 33:
                        pixels.append(panel.getpixel((u, v)) or 1)
                    elif (3 <= u < 17 or 95 <= u < 109) and 1 <= v < 3:
                        # Soft gray top lip, just below the grip's base shade.
                        pixels.append(14)
                    elif (3 <= u < 17 or 95 <= u < 109) and 3 <= v < 62:
                        # Five identical 12px ribs, one shadow and one
                        # highlight per seam. Preserve screws and side bevels.
                        pixels.append({0: 3, 1: 5}.get((v-13) % 12, 4))
                    else:
                        c = indexed.getpixel((u, v))
                        pixels.append((remap[c] or 1) if cart.getpixel((u, v))[3] else 0)
                raw = tile(pixels)
                n = tiles.setdefault(raw, 0x281+len(tiles))
                if n >= 0x3bd:
                    raise ValueError("cartridge tile overflow")
                rom[CART_TILES+n*32:CART_TILES+n*32+32] = raw
                pack_into("<H", rom, pos, n | (game+1) << 12)


def launcher_header():
    OUT.mkdir(parents=True, exist_ok=True)
    logo, mark, mark_map, mark_pal, bg, bg_map, bg_pal = selector_assets()
    start = bytearray(0x8840)
    splash(start)
    selector = bytearray(0x9860)
    selector[:len(bg)] = bg
    selector[0x8000:0x8800] = bg_map
    selector[CART_PAL:CART_PAL+32] = bg_pal
    prompt(selector)
    cartridges(selector)
    # Mode 3 preserves every BGR555 credit pixel without quantization
    # to an indexed palette. The other screens use their native tilemaps.
    credits = [(r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)
               for r, g, b in credits_image().getdata()]
    with (OUT / "eb_launcher.h").open("w") as out:
        def table(name, data):
            if not isinstance(data, list):
                data = unpack_from(f"<{len(data)//2}H", data)
            out.write(f"static const uint16_t {name}[] = {{")
            out.write(",".join(map(str, data))+"};\n")
        table("mark_tiles", mark)
        table("mark_map", mark_map)
        table("mark_pal", mark_pal)
        table("credits", credits)
        table("start_tiles", start[:300*32])
        table("start_map", start[START_MAP:START_PAL])
        table("start_pal", start[START_PAL:])
        table("selector_tiles", selector[:0x8000])
        table("selector_maps", selector[0x8000:CART_PAL])
        table("selector_pal", selector[CART_PAL:])
    return logo


if __name__ == "__main__":
    launcher_header()
