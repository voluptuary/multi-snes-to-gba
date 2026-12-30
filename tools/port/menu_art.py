"""Convert the verified patches' file-menu font, window tiles and naming art."""
from struct import unpack

from PIL import Image, ImageChops

from tools.emu.frontend import Emulator
from tools.port.reset_contracts import ROOT, verified_images


def suggestions(game, image):
    # $C1:E569. EBBR's $F8:B32D/B335 select 11-byte strings in 77-byte
    # rows, not the six-byte strings in EBGSB. Two fields are unreachable.
    ebb = game == "ebbr"
    start, size = (0x38b340, 11) if ebb else (0x15f4cf, 6)
    result = []
    for field in range(7):
        for choice in range(7):
            p = start + (7*field+choice)*size
            name = image[p:p+size].split(b"\0")[0] if not (ebb and field in (4, 6)) else b""
            if len(name) > (10 if ebb and field == 5 else 6):
                raise ValueError("invalid naming suggestion")
            result.extend(name.ljust(10, b"\0"))
    return result


def captures(game, names, scene=None):
    """Host-only reference runs. Keep just reusable artwork, never whole frames."""
    frames = []
    for naming in (False, True):
        emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=True)
        try:
            keys = {900: "a", 970: "a", 1040: "a"}
            if not naming:
                keys.update({1090+60*i: "down" for i in range(4)})
                while emu.frame < 1329:
                    emu.step("start" if emu.frame < 790 and emu.frame % 30 < 4 else keys.get(emu.frame, 0))
                    if emu.frame in (1089, 1149, 1209, 1269, 1329):
                        frames.append(emu.image())
                continue
            keys[1110] = "a"
            portraits = [None]*7
            for pc in (0xc1ec04, 0xc1e4be, 0xc1ec80, 0xc1fac0):
                emu.watch(pc)
            fields = [0, 1, 2, 3, 5] if game == "ebbr" else list(range(7))
            while emu.frame < 5500:
                hit = emu.step("start" if emu.frame < 790 and emu.frame % 30 < 4 else keys.get(emu.frame, 0))
                if not hit:
                    continue
                r = emu.regs()
                if hit.pc == 0xc1ec04:
                    field, dest, width = r["y"], r["x"], r["a"]
                    keys.update({emu.frame+180: "a", emu.frame+240: "up",
                                 emu.frame+300: "a", emu.frame+360: "start"})
                elif hit.pc == 0xc1e4be:
                    if (r["a"], r["x"], r["y"], r["db"], r["m8"], r["x8"], r["e"]) != (
                            26, field, 65535, 126, False, False, False):
                        raise ValueError(f"{game}: unexpected Don't Care entry {r}")
                elif hit.pc == 0xc1ec80:
                    expected = bytes(names[70*field:70*field+width])
                    if fields.pop(0) != field or emu.read(0x7e0000+dest, width) != expected:
                        raise ValueError(f"{game}: wrong default for field {field}")
                    portraits[field] = emu.image().crop((8, 23, 40, 47))
                else:
                    if fields:
                        raise ValueError("missing naming fields")
                    if scene is not None:
                        scene(emu)
                    return frames, portraits
            raise ValueError("naming capture timed out")
        finally:
            emu.close()


def art(game, image, scene=None):
    names = suggestions(game, image)
    frames, portraits = captures(game, names, scene)
    # $C3:F054 main font: width table and 32-byte inverted glyphs.
    widths, glyphs = [int.from_bytes(image[p:p+4], "little") & 0x3fffff
                      for p in (0x3f054, 0x3f058)]
    # Native pixel offsets skip blank rows and transparent bits during layout.
    # Pack each glyph's point offsets into a flat pool plus per-glyph
    # start/end indices; the padded per-glyph words are no longer needed.
    font_pts, font_offsets, glyph_points = [], [0], []
    for i in range(96):
        points = [240*y+x for y, row in enumerate(image[glyphs+i*32:glyphs+i*32+16])
                  for x in range(8) if not row & (128 >> x)]
        if len(points) >= 64:
            raise ValueError("oversized menu glyph")
        glyph_points.append(points)
        font_pts.extend(points)
        font_offsets.append(len(font_pts))
    for off in font_offsets:
        if off > 0xFFFF:
            raise ValueError("font offset exceeds uint16_t")
    for i in range(1, len(font_offsets)):
        if font_offsets[i] < font_offsets[i-1]:
            raise ValueError("font offsets not monotonic")
    if font_offsets[-1] != len(font_pts):
        raise ValueError("font offsets do not end at the pool size")
    for i in range(96):
        if font_pts[font_offsets[i]:font_offsets[i+1]] != glyph_points[i]:
            raise ValueError("font glyph reconstruction mismatch")
    colors = [(0, 0, 0)]

    def index(rgb):
        if rgb not in colors:
            colors.append(rgb)
        return colors.index(rgb)

    styles, borders, sprites = [], [], []
    bg = [frames[0].getpixel((x, 0)) for x in (0, 8)]
    for im in frames:
        # The top file window spans x=8..247, y=15..78 in the SNES frame.
        for xy in [(0, 0), (8, 0), (20, 40), (24, 24), (27, 26)]:
            styles.append(index(im.getpixel(xy)))
        for y in [*range(15, 23), 40, *range(71, 79)]:
            for x in [*range(8, 16), 20, *range(240, 248)]:
                rgb = im.getpixel((x, y))
                borders.append(0 if rgb in bg else index(rgb))
    for sprite in portraits:
        if sprite is None:
            sprites.extend(bytes(32*24))
        else:
            sprites.extend(0 if c in bg else index(c) for c in sprite.getdata())
    if len(colors) > 256:
        raise ValueError("file menu palette overflow")
    palette = [(r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10) for r, g, b in colors]
    return dict(names=names, widths=image[widths:widths+96], font_pts=font_pts,
                font_offsets=font_offsets, styles=styles, borders=borders,
                sprites=sprites, palette=palette+[0]*(256-len(palette)))


def beginnings_title(path, out):
    """Fit the full glow, retaining the small lettering at native resolution."""
    emu = Emulator(str(ROOT / "build/collection/ebbr/rebuilt.sfc"), render=True)
    atlas = Image.new("RGB", (240, 160*6))
    try:
        for frame in range(1891):
            emu.step("start" if frame == 340 else 0)
            if frame < 1830:
                continue
            source = emu.image()
            globe = source.crop((137, 75, 185, 123))
            if frame % 10:
                if globe != previous:
                    raise ValueError("unexpected Beginnings globe cadence")
                continue
            if frame == 1830:
                first = source
            elif frame == 1890:
                if source != first:
                    raise ValueError("Beginnings globe did not loop")
                break
            previous = globe
            y = (frame-1830)*16
            # 29/32 on both axes, with four black pixels beyond each edge.
            logo = source.crop((0, 50, 256, 146)).resize((232, 87), Image.Resampling.LANCZOS)
            atlas.paste(logo, (4, y+6))
            atlas.paste(source.crop((8, 148, 248, 202)), (0, y+98))
    finally:
        emu.close()
    pack_title(path, out, "beginnings", atlas)


def giygas_title(path, out):
    emu = Emulator(str(ROOT / "build/collection/ebgsb/rebuilt.sfc"), render=True)
    try:
        for frame in range(3701):
            emu.step("start" if frame == 340 else 0)
        source = emu.image()
        bg = Image.new("RGB", source.size, source.getpixel((0, 0)))
        if ImageChops.difference(source, bg).getbbox() != (12, 54, 243, 201):
            raise ValueError("unexpected Giygas Strikes Back title bounds")
        # Trim only empty margins. The glow and both credit lines fit 1:1.
        pack_title(path, out, "giygas", source.crop((8, 48, 248, 208)))
    finally:
        emu.close()


def pack_title(path, out, name, atlas):
    indexed = atlas.quantize(255, dither=Image.Dither.NONE)
    if name == "giygas" and indexed.convert("RGB") != atlas:
        raise ValueError("unscaled title lost source colors")
    rgb = indexed.getpalette()
    colors = [0] + [(r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)
                    for r, g, b in zip(rgb[::3], rgb[1::3], rgb[2::3])]
    tiles, maps = {bytes(64): 0}, []
    for phase in range(atlas.height//160):
        top = phase*160
        screen = indexed.crop((0, top, 240, top+160))
        screen.convert("RGB").save(path.with_name(f"{name}-title-{phase}.png"))
        cells = [0]*640
        for y in range(0, 160, 8):
            for x in range(0, 240, 8):
                block = screen.crop((x, y, x+8, y+8))
                data = bytes(i+1 if colors[i+1] else 0 for i in block.getdata())
                cells[y//8*32+x//8] = tiles.setdefault(data, len(tiles))
        maps.append(cells)
    changing = [i for i in range(640) if len({m[i] for m in maps}) > 1]
    if len(tiles) > 768 or (len(maps) > 1 and not changing) or any(
            not (15 <= i%32 <= 21 and 3 <= i//32 <= 9) for i in changing):
        raise ValueError("unexpected title tile count or animation outside globe")
    prefix = "eb_title" if name == "beginnings" else "gsb_title"
    for name, data in (("tiles", unpack(f"<{32*len(tiles)}H", b"".join(tiles))),
                       ("colors", colors), ("map", maps[0]), ("cells", changing),
                       ("globe", [m[i] for m in maps for i in changing])):
        if not data:
            continue
        out.write(f"static const uint16_t {prefix}_{name}[] = {{")
        out.write(",".join(map(str, data))+"};\n")


OPENING_HEADERS = {"ebbr": "eb_intro_art.h", "ebgsb": "eb_onett.h"}


def opening_capture(game, image, root):
    """Continue at the real review breakpoint for this patch, not a savestate."""
    from tools.port.intro_art import scene_header
    from tools.port.onett_art import onett_header

    folder = root / game
    folder.mkdir(exist_ok=True)
    name = OPENING_HEADERS[game]
    converter = {"ebbr": scene_header, "ebgsb": onett_header}[game]

    def scene(emu):
        converter(emu, image, folder / name)
        (folder / name).replace(root / name)

    return scene


def recapture_opening(game, image, root):
    # Keep precisely the same input path from reset as the full converter.
    captures(game, suggestions(game, image), opening_capture(game, image, root))


def menu_header(path):
    games = []
    for game, image in verified_images():
        # Keep all host oracles, including timing and palette data, in
        # the producing patch's namespace. Only C headers leave it.
        games.append(art(game, image, opening_capture(game, image, path.parent)))
    with path.open("w") as out:
        beginnings_title(path.parent / "ebbr" / path.name, out)
        giygas_title(path.parent / "ebgsb" / path.name, out)
        for key in games[0]:
            if key == "font_pts":
                pts = games[0][key] + games[1][key]
                out.write("static const uint16_t eb_font_pts[] = {\n")
                out.write(",".join(map(str, pts)) + "};\n")
            elif key == "font_offsets":
                pts = games[0]["font_pts"] + games[1]["font_pts"]
                out.write("static const uint16_t eb_font_offsets[2][97] = {\n")
                base = 0
                for data in games:
                    row = [v + base for v in data[key]]
                    if row[-1] != base + len(data["font_pts"]):
                        raise ValueError(
                            "font offsets do not end at the pool size")
                    out.write("{" + ",".join(map(str, row)) + "},\n")
                    base += len(data["font_pts"])
                if base != len(pts):
                    raise ValueError(
                        "font offsets do not cover the pool")
                out.write("};\n")
            else:
                kind = "uint16_t" if key == "palette" else "uint8_t"
                out.write(f"static const {kind} eb_{key}[2][{len(games[0][key])}] = {{\n")
                for data in games:
                    out.write("{" + ",".join(map(str, data[key])) + "},\n")
                out.write("};\n")
