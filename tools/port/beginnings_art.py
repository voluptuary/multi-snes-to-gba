"""EBBR only: post-roll script caption, initial map and walking sprites."""
from struct import unpack_from

from tools.port.fidelity import Route


# Tick zero is the first completed frame after $C4:9E58. Input becomes
# effective at +717, while the room palette is still fading in.
AFTER_ROLL = Route("ebbr", "after-roll", ((716, ""),),
                   (30, 271, *range(272, 315, 3), 493, *range(494, 537, 3),
                    707, 708, 710, 712, 714, 715))
BEDROOM = Route("ebbr", "first-room",
                ((93, "left"), (6, ""), (38, "right"), (6, ""),
                 (18, "up"), (13, "up+right"), (18, "down+right"), (16, "down"),
                 (23, "down+left"), (15, "up+left"), (8, "")),
                tuple(range(254)))
# Continue from BEDROOM's last idle tick. Door contact is tick 30; the
# battle transition starts at 251. Never splice in a saved encounter.
LAMP = Route("ebbr", "lamp", ((16, "left"), (24, "up"), (211, "")), tuple(range(251)), events=True)
SWIRL = Route("ebbr", "swirl", ((151, ""),), tuple(range(151)), events=True)


def swirl_windows(image):
    """Compile EBBR's $E0:A040 window list to pairs of GBA WINxH values."""
    def span(left, right):
        # SNES right edge inclusive, GBA exclusive; empty must not wrap.
        left, right = max(0, left-8), min(240, right+1-8)
        return (left << 8 | right) if left < right else 0

    result = []
    for pointer in unpack_from("<23I", image, 0x20a040):
        pos = pointer & 0x3fffff
        mode = image[pos]
        if mode not in (1, 4):
            raise ValueError("unexpected EBBR window transfer mode")
        size = 2 if mode == 1 else 4
        pos += 1
        lines = []
        while image[pos]:
            control = image[pos]
            pos += 1
            count = control & 127 or 128
            if len(lines)+count > 224:
                raise ValueError("oversized EBBR window table")
            for row in range(count):
                if not row or control & 128:
                    pair = (span(*image[pos:pos+2]),
                            span(*image[pos+2:pos+4]) if size == 4 else 0)
                    pos += size
                lines.append(pair)
        if len(lines) != 224:
            raise ValueError("short EBBR window table")
        result.extend(value for pair in lines[32:192] for value in pair)
    if any(result[:320]) or result[-320:] != [240, 0]*160:
        raise ValueError("unexpected EBBR swirl endpoints")
    return result


def swirl_objects(image, data):
    """Union the two spans into twelve 64x64 4bpp object windows.

    Emit only changed eight-pixel rows, never room or actor colors.
    The last column and bottom row extend beyond the GBA viewport.
    """
    windows = swirl_windows(image)
    changes, starts = [], [0]
    previous = [0]*(12*64*8)
    for base in range(0, len(windows), 320):
        for y in range(160):
            a, b = windows[base+2*y:base+2*y+2]
            for x in range(0, 240, 8):
                mask = sum(1 << i for i in range(8)
                           if a >> 8 <= x+i < a & 255 or b >> 8 <= x+i < b & 255)
                obj = y//64*4+x//64
                tile = (y//8 % 8)*8+x//8 % 8
                dest = obj*512+tile*8+y % 8
                if mask != previous[dest]:
                    changes.extend((dest, mask))
                    previous[dest] = mask
        if len(changes)-starts[-1] > 2048 or len(changes) > 65535:
            raise ValueError("EBBR object window update exceeds VBlank budget")
        starts.append(len(changes))
    data["swirl"] = changes
    data["swirl_starts"] = starts
    data["swirl_bits"] = [sum(((mask >> i) & 1) << (4*i) for i in range(4))
                          for mask in range(16)]


def lamp_event(image, data):
    """Resolve the first type-2 door and motion constants in the EBBR patch."""
    x, y = 996, 426
    sector = 0x100000+4*((y & ~31)+x//32)
    base = unpack_from("<I", image, sector)[0] & 0x3fffff
    count = unpack_from("<H", image, base)[0]
    records = [unpack_from("<BBBH", image, base+2+5*i) for i in range(count)]
    if ((y % 32, x % 32, 2, 0xe48) not in records
            or unpack_from("<IH", image, 0xf0e48) != (0xf6a880, 0x8313)
            or image[0x36a880:0x36a892] != bytes.fromhex(
                "06 11 03 ac a8 f6 00 04 3c 03 1f 03 1f f1 01 00 e9 03")):
        raise ValueError("unexpected EBBR bedroom door script")
    data["door"] = [x, y]
    # $F8:6F76: vertical velocity, twelve four-step shake cycles, then
    # a 120-step orbit ($F8:6EC5) and pursuit at six pixels per update.
    if (image[0x386f76:0x386fa2] != bytes.fromhex(
            "40 80 ff 01 0c 06 01 2b 02 00 2c fe ff 06 01 2b fe ff 2c fe ff "
            "06 01 2b fe ff 2c 02 00 06 01 2b 02 00 2c 02 00 2f 0b 00 02 40 00 00")
            or image[0x386fae:0x386fc7] != bytes.fromhex(
                "01 78 42 c5 6e f8 14 02 02 55 f5 14 03 02 32 00 06 01 02 42 85 a6 c0 00 06")):
        raise ValueError("unexpected lamp motion script")
    data["slopes"] = unpack_from("<16H", image, 0x41fdf)
    data["vectors"] = unpack_from("<112H", image, 0x4205d)


def caption(image):
    # $F8:AF3F: 01, horizontal inset, static text, 09, 00. The roll's
    # font is not the menu font. Keep only the glyph ink, not a screenshot.
    command, inset = image[0x38af3f:0x38af41]
    text = image[0x38af41:0x38af65]
    if command != 1 or text[-2:] != b"\x09\x00" or not all(80 <= c < 176 for c in text[:-2]):
        raise ValueError("unexpected Beginnings time caption")
    widths, glyphs = (p & 0x3fffff for p in unpack_from("<II", image, 0x3f084))
    x = 32-8+inset
    mask = bytearray(240*16)
    for code in text[:-2]:
        index = code-80
        width = image[widths+index]+1
        if width > 16 or x+width > 240:
            raise ValueError("Beginnings caption overflow")
        for u in range(width):
            for v in range(16):
                if not image[glyphs+32*index+16*(u//8)+v] & (128 >> (u & 7)):
                    mask[v*240+x+u] = 1
        x += width
    return unpack_from("<1920H", mask)


def planar(vram, base, x, y):
    row = base+2*(y & 7)
    return sum(((vram[row+d] >> (7-(x & 7))) & 1) << n
               for n, d in enumerate((0, 1, 16, 17)))


def sprite(vram, base, x, y):
    # Two consecutive 16x16 objects in the SNES pattern table.
    return planar(vram, base+32*(x//8)+64*(y//16)+512*((y//8) & 1), x, y)


def first_room(emu, image, path, data):
    from tools.port.lamp_battle import BATTLE

    emu.unwatch()
    AFTER_ROLL.capture(emu, path.parent)
    if (unpack_from("<II", emu.wram, 0x9875) != (0x1f8c0000, 0x0d690000)
            or unpack_from("<HH", emu.wram, 0x31) != (7948, 3321)
            or bytes(emu.wram[0x500:0x510]) != bytes.fromhex(
                "78 57 00 3a 78 67 02 3a 58 4b 04 34 58 5b 06 34")):
        raise ValueError("unexpected EBBR first room entry")
    entry = emu.save_state()
    data["caption"] = caption(image)
    data["collision"] = bytes(emu.wram[0xe000:0xf000])
    BEDROOM.capture(emu, path.parent)
    lamp_event(image, data)
    LAMP.capture(emu, path.parent)
    swirl_objects(image, data)
    SWIRL.capture(emu, path.parent)
    BATTLE.capture(emu, path.parent, image, data)
    emu.load_state(entry)
    emu.run(84)  # full brightness, idle
    idle = emu.save_state()
    vram = bytes(emu.vram)
    palette = unpack_from("<256H", emu.wram, 0x200)
    colors = [0]
    tiles = {bytes(64): 0}

    def ink(color):
        if color not in colors[1:]:
            colors.append(color)
        return colors.index(color, 1)

    def tile(fn, x, y):
        pixels = bytes(fn(x+u, y+v) for v in range(8) for u in range(8))
        return tiles.setdefault(pixels, len(tiles))

    def room(x, y):
        # World (7936,3328) starts at the second 32x32 screen block.
        word = unpack_from("<H", vram, 0x7800+(y//8)*64+(x//8)*2)[0]
        pixel = planar(vram, (word & 1023)*32, x ^ (7 if word & 0x4000 else 0),
                       y ^ (7 if word & 0x8000 else 0))
        return ink(palette[16*((word >> 10) & 7)+pixel] if pixel else 0)

    data["room_map"] = [tile(room, x, y) for y in range(0, 128, 8) for x in range(0, 256, 8)]

    def lamp(x, y):
        pixel = sprite(vram, 0x8080, x, y)
        return ink(palette[160+pixel]) if pixel else 0

    data["lamp"] = [tile(lamp, x, y) for y in range(0, 32, 8) for x in (0, 8)]
    actors = []
    for direction, keys in enumerate(("up", "up+right", "right", "down+right",
                                      "down", "down+left", "left", "up+left")):
        emu.load_state(idle)
        if "up" in keys:
            # Clear the bed before walking north.
            emu.run(53, "left")
            emu.run(6)
        for phase, frames in enumerate((3, 8 if "up" in keys else 3)):
            emu.run(frames, keys)
            patterns = bytes(emu.vram)
            mirror = direction in (1, 2, 3) or (direction == 0 and phase)

            def actor(x, y):
                pixel = sprite(patterns, 0x8000, 15-x if mirror else x, y)
                return ink(palette[208+pixel]) if pixel else 0

            actors.extend(tile(actor, x, y) for y in range(0, 32, 8) for x in (0, 8))
    # Charblocks 0/1 hold the original and shadow variants. In the
    # latter each byte is biased by 64 for subtractive color math.
    if len(colors) > 64 or len(tiles) > 256:
        raise ValueError("EBBR room exceeds BG palette or tile budget")
    data["actors"] = actors
    data["room_colors"] = colors
    data["room_tiles"] = [value for pixels in tiles for value in unpack_from("<32H", pixels)]
