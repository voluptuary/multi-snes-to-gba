"""Pack the three opening Onett map strips, not a recording of the pans."""
from struct import unpack_from
from tools.port.event_trace import capture_steps
from tools.port.fidelity import Route


# Frames after the foreground return. Samples cover the static map objects
# at full brightness. Palette fades and motion are generated on the GBA.
SHOTS = (
    (148, 575, (180, 236, 292, 348, 404, 450), 705),
    (959, 1404, (992, 1050, 1110, 1170, 1230, 1280), 1600),
    (1786, 2358, (1820, 1900, 1980, 2060, 2140, 2220, 2300, 2380, 2460), 2780),
)

ROOM_SAMPLES = (3034, 3045, 3047, 3095, 3695, 3700, 3704, 3723, 3751, 3761,
                3833, 3893, 3894, 3895, 3902, 3910, 3912, 3915, 3950)
WALK = Route("ebgsb", "walk", ((93, "left"), (6, "")), tuple(range(93)))
RETURN = Route("ebgsb", "return", ((38, "right"), (6, "")), tuple(range(38)))
DOORS = Route("ebgsb", "door", ((130, "left"), (171, ""), (4, "right"), (140, "")),
              (110, 154, 238, 264, 275, 300, 366, 444), events=True)
REEXIT = Route("ebgsb", "lit-exit", ((4, "left"), (146, "")), (0, 44, 103, 140, 149), events=True)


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


def upstairs(emu, path, table, image, state, tile, ink, actors, colors, unique):
    """Cold bedroom exit, upstairs landing and the lit return room."""
    # $C0:7477 searches the sector list for (row, column, type, offset).
    destinations = []
    for x, y, expected in ((996, 138, 0x615), (958, 125, 0x4da)):
        ptr = 0x100000+4*((y & ~31)+x//32)
        base = unpack_from("<I", image, ptr)[0] & 0x3fffff
        count = unpack_from("<H", image, base)[0]
        records = [unpack_from("<BBBH", image, base+2+5*i) for i in range(count)]
        if (y % 32, x % 32, 2, expected) not in records:
            raise ValueError("unexpected upstairs door")
        text, flag, dy, dx, style = unpack_from("<IHHHB", image, 0xf0000+expected)
        if flag or style != 7 or text != (0xc99930 if expected == 0x615 else 0):
            raise ValueError("unexpected door event")
        facing = {3: 6, 2: 2}[dy >> 14]
        destinations.extend((x, y, dx*8+(8 if facing != 2 else 0), (dy & 0x3fff)*8, facing))
    table("doors", destinations)
    emu.load_state(state)
    night = unpack_from("<128H", emu.wram, 0x300)
    light = []
    for tick, buttons, _ in capture_steps(DOORS, emu, path.parent):
        emu.step(buttons)
        if tick in DOORS.samples:
            emu.image().crop((8, 32, 248, 192)).save(path.with_name(f"door-ref-{tick}.png"))
        if tick == 232 or 258 <= tick <= 288:
            light.append(emu.image())
        if tick in (300, 444):
            n = 2 if tick == 300 else 7
            if tuple(destinations[n:n+3]) != tuple(unpack_from("<5H", emu.wram, 0x9877)[::2]):
                raise ValueError("upstairs arrival mismatch")
            if tick == 300:
                hall = emu.save_state()
    lit = emu.save_state()
    REEXIT.capture(emu, path.parent)
    emu.load_state(lit)
    day = unpack_from("<128H", emu.wram, 0x300)
    tiles = list(unique)
    actor_inks = {i for index in actors[24:] for i in tiles[index] if i}
    daylight = colors.copy()
    for i in actor_inks:
        daylight[i] = day[night.index(colors[i])]

    def daylight_pixel(c):
        if c not in daylight[1:]:
            daylight.append(c)
        return daylight.index(c, 1)

    for name, origin, key in (("lit", (7936, 1024), "right"), ("hall", (7424, 896), "left")):
        if name == "hall":
            emu.load_state(hall)
        table(name+"_collision", emu.wram[0xe000:0xf000], 8)
        # Unwrap fixed room cells across the camera corridor. Omit the
        # centered player and require every overlapping sample to agree.
        fixed = {}
        for i in range(97):
            x, y = unpack_from("<HH", emu.wram, 0x31)
            emu.step(key)
            if i not in (0, 32, 65, 96):
                continue
            im = emu.image()
            for v in range(128):
                sy = origin[1]+v-y-1
                for u in range(256):
                    sx = origin[0]+u-x
                    if not 0 <= sx < 256 or (120 <= sx < 136 and 88 <= sy < 120):
                        continue
                    c = ink(im.getpixel((sx, sy)))
                    if fixed.setdefault((u, v), c) != c:
                        raise ValueError(f"moving {name} object at {u},{v}")
        def background(u, v):
            return daylight_pixel(fixed[u, v])
        table(name+"_map", [tile(background, x, y) for y in range(0, 128, 8)
                            for x in range(0, 256, 8)])
    if len(daylight) > 256:
        raise ValueError("upstairs palette overflow")
    table("day_colors", daylight)
    # Only palette changes are needed for the first light switch.
    samples = {}
    for i, rgb in enumerate(light[-1].getdata()):
        samples.setdefault(ink(rgb), (i % 256, i // 256))
    table("lighting", [ink(im.getpixel(samples[c])) if c in samples else c
                       for im in light for c in daylight])


def bedroom(emu, path, table, image):
    """Convert the bedroom tile plane, bed variants and transparent actor."""
    poses, shake = {}, []
    for frame in range(SHOTS[-1][-1]+1, 3951):
        emu.step(0)
        if frame == 3034:
            vram = bytes(emu.vram)
            palette = unpack_from("<128H", emu.wram, 0x200)
        if frame in ROOM_SAMPLES:
            im = emu.image()
            poses[frame] = im
            im.crop((8, 32, 248, 192)).save(path.with_name(f"onett-ref-{frame}.png"))
        if 3693 <= frame < 3894:
            # Display lags the WRAM scroll by a variable number of blanks
            # during the impact. Measure the visible offset on the left wall.
            wall = emu.image().crop((36, 48, 100, 150))
            offsets = [y for y in range(-16, 17)
                       if poses[3045].crop((36, 48+y, 100, 150+y)) == wall]
            if len(offsets) != 1:
                raise ValueError(f"ambiguous earthquake offset at {frame}")
            if not shake or offsets[0]+32 != shake[-1]:
                shake.extend((frame-3693, offsets[0]+32))
        if 3894 <= frame <= 3950:
            xy = unpack_from("<HH", emu.wram, 0x31)
            if xy != (8008-min(16, frame-3893), 984+10*(frame >= 3914)):
                raise ValueError(f"unexpected dismount camera at {frame}")
    table("quake", shake, 8)
    state = emu.save_state()
    table("collision", emu.wram[0xe000:0xf000], 8)
    if unpack_from("<II", emu.wram, 0x9875) != (0x1fb89fe0, 0x04528000):
        raise ValueError("unexpected bedroom initial position")
    # The west wall and door stream in beyond the original viewport.
    emu.run(65, "left")
    west = bytes(emu.vram)

    # World origin (8000,985). Reconstruct the empty bed after dismount,
    # replacing the standing actor with the previously unobstructed floor.
    empty = poses[3912].crop((8, 0, 256, 224))
    empty.paste(poses[3045].crop((104, 88, 120, 128)), (112, 88))
    colors, unique = [0], {bytes(64): 0}

    def ink(rgb):
        r, g, b = rgb
        return (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)

    def pixel(c):
        # Entry zero is transparent on the actor plane.
        if c not in colors[1:]:
            colors.append(c)
        return colors.index(c, 1)

    def tile(fn, x, y):
        data = bytes(fn(x+i, y+j) for j in range(8) for i in range(8))
        return unique.setdefault(data, len(unique))

    def room(x, y):
        bank = west if x < 0 else vram
        u, v = 8000+x, 985+y
        addr = 0x7000 + ((u >> 3 & 32) << 6) + (v >> 3 & 31)*64 + (u >> 3 & 31)*2
        word = unpack_from("<H", bank, addr)[0]
        row = (word & 1023)*32 + 2*((v & 7) ^ (7 if word & 0x8000 else 0))
        bit = (7-u%8) ^ (7 if word & 0x4000 else 0)
        index = sum(((bank[row+d] >> bit) & 1) << j for j, d in enumerate((0, 1, 16, 17)))
        c = palette[index+16*((word >> 10) & 7)]
        # Only the furniture and bed region contains map objects.
        if 0 <= x < 192 and 48 <= y < 128:
            obj = ink(empty.getpixel((x, y)))
            if obj != c:
                c = obj
        return pixel(c)

    cells = [0]*2048
    for y in range(0, 224, 8):
        for x in range(-64, 256, 8):
            cells[(1024 if x < 0 else 0)+y*4+(x//8 & 31)] = tile(room, x, y)
    table("room_map", cells)
    beds = []
    for frame in (3045, 3047, 3095, 3893):
        def bed(x, y):
            return pixel(ink(poses[frame].getpixel((x-8, y))))
        beds.extend(tile(bed, x, y) for y in range(88, 112, 8) for x in range(128, 160, 8))
    table("beds", beds)
    actors = []
    for frame in (3894, 3895, 3910):
        def actor(x, y):
            rgb = poses[frame].getpixel((x, y))
            return 0 if rgb == empty.getpixel((x+8-min(16, frame-3894), y)) else pixel(ink(rgb))
        actors.extend(tile(actor, x, y) for y in range(88, 120, 8) for x in (120, 128))
    # Separate the 16x32 player plane from the known floor. The camera
    # shows the previous WRAM position. NE needs a run-up away from bed.
    directions = ("up", "up+right", "right", "down+right",
                  "down", "down+left", "left", "up+left")
    for direction, keys in enumerate(directions):
        emu.load_state(state)
        if direction == 1:
            emu.run(32, "left")
        for tick in range(11):
            ox, oy = unpack_from("<HH", emu.wram, 0x31)
            emu.step(keys)
            if tick not in (4, 10):
                continue
            im = emu.image()

            def walking(x, y):
                c = ink(im.getpixel((x, y)))
                return 0 if c == colors[room(ox-8000+x, oy-984+y)] else pixel(c)

            actors.extend(tile(walking, x, y) for y in range(88, 120, 8) for x in (120, 128))
    emu.load_state(state)
    WALK.capture(emu, path.parent)
    RETURN.capture(emu, path.parent)
    upstairs(emu, path, table, image, state, tile, ink, actors, colors, unique)
    if len(unique) > 768 or len(colors) > 256:
        raise ValueError("bedroom tile or palette overflow")
    table("actors", actors)
    table("room_colors", colors)
    table("room_tiles", unpack_from(f"<{len(unique)*32}H", b"".join(unique)))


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
        bedroom(emu, path, table, image)
