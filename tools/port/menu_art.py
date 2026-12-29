"""Convert the verified patches' file-menu font, window tiles and naming art."""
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
    font = []
    for i in range(96):
        points = [240*y+x for y, row in enumerate(image[glyphs+i*32:glyphs+i*32+16])
                  for x in range(8) if not row & (128 >> x)]
        if len(points) >= 64:
            raise ValueError("oversized menu glyph")
        font.extend([len(points), *points, *([0]*(63-len(points)))])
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
    return dict(names=names, widths=image[widths:widths+96], font=font, styles=styles,
                borders=borders, sprites=sprites, palette=palette+[0]*(256-len(palette)))


def menu_header(path):
    from tools.port.intro_art import scene_header
    from tools.port.onett_art import onett_header
    games = []
    for game, image in verified_images():
        def scene(emu):
            if game == "ebbr":
                scene_header(emu, image, path.with_name("eb_intro_art.h"))
            else:
                onett_header(emu, image, path.with_name("eb_onett.h"))
        games.append(art(game, image, scene))
    with path.open("w") as out:
        for key in games[0]:
            kind = "uint16_t" if key in ("palette", "font") else "uint8_t"
            out.write(f"static const {kind} eb_{key}[2][{len(games[0][key])}] = {{\n")
            for data in games:
                out.write("{" + ",".join(map(str, data[key])) + "},\n")
            out.write("};\n")
