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
        # The stationary object at (100,69) uses OBJ palette 2. The
        # controllable actor is always a separate transparent layer.
        if 100 <= x < 116 and 69 <= y < 101:
            pixel = sprite(vram, 0x8080, x-100, y-69)
            if pixel:
                return ink(palette[160+pixel])
        word = unpack_from("<H", vram, 0x7800+(y//8)*64+(x//8)*2)[0]
        pixel = planar(vram, (word & 1023)*32, x ^ (7 if word & 0x4000 else 0),
                       y ^ (7 if word & 0x8000 else 0))
        return ink(palette[16*((word >> 10) & 7)+pixel] if pixel else 0)

    data["room_map"] = [tile(room, x, y) for y in range(0, 128, 8) for x in range(0, 256, 8)]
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
    if len(colors) > 256 or len(tiles) > 768:
        raise ValueError("EBBR room exceeds BG palette or tile budget")
    data["actors"] = actors
    data["room_colors"] = colors
    data["room_tiles"] = [value for pixels in tiles for value in unpack_from("<32H", pixels)]
