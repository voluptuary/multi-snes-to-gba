"""Pack the three opening Onett map strips, not a recording of the pans."""
from struct import unpack_from


# Frames after the foreground return. Samples cover the static map objects
# at full brightness. Palette fades and motion are generated on the GBA.
SHOTS = (
    (148, 575, (180, 236, 292, 348, 404, 450), 705),
    (959, 1404, (992, 1050, 1110, 1170, 1230, 1280), 1600),
    (1786, 2358, (1820, 1900, 1980, 2060, 2140, 2220, 2300, 2380, 2460), 2780),
)


def camera(shot, frame):
    """Verify the fixed point velocity and initial fractional phase."""
    if shot == 2:
        t = max(0, min(frame, 2358)-1806)
        return 2536, 776 if frame < 1806 else 774-((t*65281+32257) >> 16)
    if shot and frame < 978:
        return 1872, 1312
    t = max(0, frame-(978 if shot else 149))
    delta = (t*46341+59913) >> 16
    return (1873+delta, 1311-delta) if shot else (1955-delta, 1655-delta)


def collect(emu, path):
    emu.unwatch()
    emu.watch(0xc1ff2a)
    for i in range(450):
        if emu.step("a" if i == 200 else 0):
            break
    else:
        raise ValueError("Onett foreground did not return")
    emu.unwatch()
    strips, objects, colors, tiles = [], {}, [], []
    frame = -1
    for shot, (start, stop, samples, caption) in enumerate(SHOTS):
        cells = {}
        while frame < caption:
            frame += 1
            emu.step(0)
            if frame < start:
                continue
            x, y = unpack_from("<HH", emu.wram, 0x31)
            if frame <= stop and (x, y) != camera(shot, frame):
                raise ValueError(f"camera diverged at frame {frame}: {x},{y}")
            if frame == start:
                palette = list(unpack_from("<128H", emu.wram, 0x200))
                if not shot:
                    colors = palette
                    for n in range(512):
                        block = emu.vram[n*32:n*32+32]
                        tiles.append(bytes(sum(((block[2*v+d] >> (7-u)) & 1) << j
                                               for j, d in enumerate((0, 1, 16, 17)))
                                           for v in range(8) for u in range(8)))
                elif colors[32:128] != palette[32:]:
                    raise ValueError("map palette changed")
            if frame <= stop and (frame % 8 == 0 or frame in (start, stop)):
                # SNES 64x32 streamed tilemap. Unwrap only the visible
                # corridor; the GBA renderer streams rows independently.
                for v in range((y+24)//8, (y+200)//8+1):
                    for u in range(x//8, (x+255)//8+1):
                        addr = 0x7000 + ((u & 32) << 6) + (v & 31)*64 + (u & 31)*2
                        word = unpack_from("<H", emu.vram, addr)[0]
                        if word and cells.setdefault((u, v), word) != word:
                            raise ValueError("non-static Onett cell")
            if frame in samples:
                # Match the displayed camera, one VBlank behind WRAM.
                ox, oy = camera(shot, min(frame-1, stop))
                im = emu.image()
                im.crop((8, 32, 248, 192)).save(path.with_name(f"onett-ref-{frame}.png"))
                for i, (r, g, b) in enumerate(im.getdata()):
                    u, v = ox+i%256, oy+i//256+1
                    word = cells.get((u//8, v//8))
                    if not word:
                        continue
                    bg = terrain(tiles, word, u, v)
                    ink = (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)
                    if colors[bg] != ink:
                        # Fixed signs, lights and mailbox. Reject changing
                        # object pixels rather than baking in animation.
                        if objects.setdefault((u, v), ink) != ink:
                            raise ValueError("moving object in opening map")
            if frame == caption:
                emu.image().crop((8, 32, 248, 192)).save(path.with_name(f"onett-ref-{frame}.png"))
        strips.append(cells)
    return tiles, strips, colors, objects


def terrain(tiles, word, x, y):
    dx = (x & 7) ^ (7 if word & 0x4000 else 0)
    dy = (y & 7) ^ (7 if word & 0x8000 else 0)
    return tiles[word & 1023][dy*8+dx] + ((word >> 10) & 7)*16


def onett_header(emu, image, path):
    tiles, strips, colors, objects = collect(emu, path)
    # Use 8bpp GBA tiles so object and terrain colors can share a cell.
    # These strips are for the uninteractive flyover, not collision data.
    for ink in sorted(set(objects.values())):
        if ink not in colors:
            colors.append(ink)
    if len(colors) > 256:
        raise ValueError("Onett palette overflow")
    for c in colors:
        if not 0 <= c <= 0x7FFF:
            raise ValueError("Onett palette entry outside BGR555")
    unique, maps, bases, origins = {bytes(64): 0}, [], [], []
    for cells in strips:
        top = min(v for u, v in cells)
        bases.append(len(maps))
        origins.append(top)
        rows = [0]*((max(v for u, v in cells)-top+1)*64)
        for (u, v), word in cells.items():
            pixels = bytearray()
            for y in range(v*8, v*8+8):
                for x in range(u*8, u*8+8):
                    ink = objects.get((x, y))
                    pixels.append(terrain(tiles, word, x, y) if ink is None else colors.index(ink))
            index = unique.setdefault(bytes(pixels), len(unique))
            pos = (v-top)*64+(u & 63)
            if rows[pos] and rows[pos] != index:
                raise ValueError("Onett row alias")
            rows[pos] = index
        maps.extend(rows)
    if len(unique) > 768:
        raise ValueError("Onett tiles overlap screen blocks")
    raw = b"".join(unique)
    # $E1:0B86: 02 0C, 01 horizontal offset, text, 09 00.
    # 08 01 is a runtime substitution; retain no default player name.
    captions = image[0x210b86:0x210bd2].split(b"\x09\x00")[:3]
    if len(captions) != 3 or captions[2][4:6] != b"\x08\x01":
        raise ValueError("unexpected Onett caption format")
    # The base palette, padded to 256, must reproduce the old 16 x 256
    # table exactly when scaled by each level.
    padded = colors + [0]*(256-len(colors))
    old = [sum(((((c >> shift) & 31)*level)//15) << shift
               for shift in (0, 5, 10))
           for level in range(16) for c in padded]
    for level in range(16):
        scale = level*4370
        scaled = [sum(((((c >> shift) & 31)*scale) >> 16) << shift
                      for shift in (0, 5, 10)) for c in colors]
        if scaled + [0]*(256-len(scaled)) != old[level*256:(level+1)*256]:
            raise ValueError("Onett palette scaling mismatch")
    # Host-only oracle for the actual palette RAM writes in mGBA.
    path.with_name("onett-palette-ref.bin").write_bytes(
        b"".join(c.to_bytes(2, "little") for c in old))
    widths, font = [int.from_bytes(image[p:p+4], "little") & 0x3fffff
                    for p in (0x3f084, 0x3f088)]
    with path.open("w") as out:
        def table(name, values, bits=16):
            out.write(f"static const uint{bits}_t onett_{name}[] = {{")
            out.write(",".join(map(str, values))+"};\n")
        table("tiles", unpack_from(f"<{len(raw)//2}H", raw))
        table("map", maps)
        table("base", bases)
        table("top", origins)
        table("colors", colors)
        table("width", image[widths:widths+96], 8)
        table("font", image[font:font+96*32], 8)
        table("captions", b"".join(c[3:].ljust(36, b"\0") for c in captions), 8)
