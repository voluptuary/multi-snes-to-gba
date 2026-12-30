"""EBBR's first combat window, enemy, and wave plane. No composited art."""
from struct import unpack_from

from PIL import Image

from tools.port.fidelity import Route


class BattleRoute(Route):
    def capture(self, emu, folder, image, data):
        if folder.name != self.game:
            raise ValueError("wrong source title for Haunted Lamp battle")
        for tick, keys, _ in self.steps():
            emu.step(keys)
            if tick == 0:
                initial = bytes(emu.vram)
                colors = unpack_from("<144H", emu.wram, 0x200)
            if tick == 130:
                commands = bytes(emu.vram)
            if tick == 140:
                convert(image, data, initial, commands, bytes(emu.vram), colors)
            if tick == 200:
                ready = emu.save_state()
            if tick in self.samples:
                # Keep the text, whole enemy and both counters at 1:1.
                # Drop empty margins and trim the animated band, not glyphs.
                # The panel rises eight source pixels on command entry.
                plate = 151 if tick < 130 else 143
                src, view = emu.image(), Image.new("RGB", (240, 160))
                for y, top, h in ((0, 7, 48), (48, 95, 48), (96, plate, 64)):
                    view.paste(src.crop((8, top, 248, top+h)), (0, y))
                view.save(folder / f"{self.name}-ref-{tick}.png")
        # Exploration starts only *after* recording the continuous route.
        command_graph(emu, ready, data)


_moves = ("right", "down", "right", "right", "up", "left", "left")
_inputs = ((201, ""),) + tuple(step for key in _moves for step in ((3, key), (11, "")))
_inputs += ((36, "left"), (14, ""))
BATTLE = BattleRoute("ebbr", "lamp-battle", _inputs, tuple(range(sum(n for n, _ in _inputs))))


def command_graph(emu, ready, data):
    """Resolve the six commands' asymmetric links from source button inputs."""
    def cursor():
        cells = unpack_from("<192H", emu.vram, 0xf800)
        hits = [i for i, word in enumerate(cells) if word in (0x2441, 0x268d)]
        if len(hits) != 1 or cells[hits[0]+32] != cells[hits[0]]+16:
            raise ValueError("missing EBBR combat cursor")
        return hits[0]-33  # drop the SNES tile border on the left and top

    emu.load_state(ready)
    pending, links = {cursor(): ready}, {}
    while pending:
        src, state = pending.popitem()
        if src in links:
            continue
        if not 0 <= src < 160 or len(links) >= 6:
            raise ValueError("unexpected EBBR combat menu layout")
        links[src] = []
        for key in ("right", "left", "up", "down"):
            emu.load_state(state)
            emu.step(key)
            emu.run(5, 0)
            dest = cursor()
            links[src].append(dest)
            if dest not in links:
                pending[dest] = emu.save_state()
    cells = sorted(links)
    if cells != [33, 39, 49, 103, 108, 113]:
        raise ValueError("wrong EBBR combat command cells")
    data["fight_cells"] = cells
    data["fight_links"] = [cells.index(dest) for src in cells for dest in links[src]]


def lettering(image, data):
    # $F7:F44F sets a flag, prints the prefix, then calls $EF:794B.
    # Specialize only the singular article-bearing $D5:A7E5 entry.
    if (image[0x37f44f:0x37f452] != b"\x04\x5a\x03"
            or image[0x37f460:0x37f467] != b"\x08\x4b\x79\xef\x00\x03\x02"
            or image[0x2f796c:0x2f7970] != b"\x1c\x0d\x5e\x02"
            or image[0x15a7e5] != 1):
        raise ValueError("unexpected EBBR confrontation script")
    enemy = image[0x15a7e6:0x15a7ff].split(b"\0")[0]
    text = image[0x37f452:0x37f460]+bytes(ord(c)+48 for c in "the ")+enemy+b"\x5e"
    widths, glyphs = (x & 0x3fffff for x in unpack_from("<II", image, 0x3f054))
    offsets, points, x = [0], [], 0
    for c in text:
        if not 80 <= c < 176:
            raise ValueError("unprintable encounter text")
        index = c-80
        for y, row in enumerate(image[glyphs+32*index:glyphs+32*index+16]):
            for dx in range(8):
                if not row & (128 >> dx):
                    points.append(64*((x+dx)//8+22*(y//8))+8*(y % 8)+(x+dx) % 8)
        offsets.append(len(points))
        x += image[widths+index]+1
    if x > 176 or max(points) >= 44*64:
        raise ValueError("confrontation line too wide")
    data["fight_text"] = points
    data["fight_offsets"] = offsets
    # Smaller fonts for the name on the status panel and command border.
    for idx, label, height in ((2, "status", 16), (3, "command", 8)):
        widths, glyphs = (x & 0x3fffff for x in unpack_from("<II", image, 0x3f054+12*idx))
        data[label+"_widths"] = image[widths:widths+96]
        data[label+"_font"] = image[glyphs:glyphs+height*96]


def convert(image, data, initial, commands, blink, colors):
    from tools.port.beginnings_art import planar

    lettering(image, data)
    # $C0:AF24 vertical distortion, signed product high byte at amplitude
    # $2000. Preserve negative rounding and wrap the phase at 256.
    data["fight_wave"] = [(n//8) & 0xffff for n in unpack_from("<256b", image, 0xb425)]
    data["fight_colors"] = colors[:32]+colors[128:144]+colors[32:48]
    words = unpack_from("<1024H", initial, 0xb800)
    if any((w & 0x3fff) not in range(0x800, 0x808) for w in words):
        raise ValueError("wrong Haunted Lamp background")
    data["fight_bg"] = [(w & 7) | ((w >> 14) << 10) | 0x3000 for w in words]
    data["fight_patterns"] = [
        sum(planar(initial, 0x2000+32*i, x+j, y) << (4*j) for j in range(4))
        for i in range(8) for y in range(8) for x in (0, 4)]

    tiles = [bytes(64)]
    immutable = {tiles[0]: 0}

    def add(pixels, unique=False):
        tile = bytes(pixels)
        # Never alias a blank glyph cell which the native renderer will
        # later write, even when it currently matches a static tile.
        if not unique:
            if tile in immutable:
                return immutable[tile]
            immutable[tile] = len(tiles)
        tiles.append(tile)
        return len(tiles)-1

    def ui(vram, word):
        # BG3: 2bpp, eight four-color banks, 8x8 flips.
        for y in range(8):
            offset = 0xc000+16*(word & 1023)+2*(y ^ (7 if word & 0x8000 else 0))
            lo, hi = vram[offset:offset+2]
            for x in range(8):
                bit = x ^ (0 if word & 0x4000 else 7)
                c = ((lo >> bit) & 1) | (((hi >> bit) & 1) << 1)
                yield (word >> 8 & 28)+c if c else 0

    def cell(vram, x, y):
        return ui(vram, unpack_from("<H", vram, 0xf800+y*64+x*2)[0])

    # Writable 8bpp cells: dialogue, plate name and command name. Do not
    # bake the source run's player name, message or numbers into these.
    for _ in range(44):
        add([3]*64, True)
    for y in range(2):
        for x in range(4):
            add((18+((i//32 ^ i//4) & 1) for i in range(64)), True)
    for _ in range(5):
        add([3]*64, True)
    message, menu, plate = [], [], []
    for y in range(6):
        for x in range(32):
            message.append(1+22*(y-1)+x-4 if y in (1, 2) and 4 <= x < 26
                           else add(cell(initial, (x+1) % 32, y+1)))
            menu.append(53+x-2 if y == 0 and 2 <= x < 7
                        else add(cell(commands, (x+1) % 32, y+1)))
    for y in range(8):
        for x in range(32):
            if y in (1, 2) and 13 <= x < 17:
                plate.append(45+4*(y-1)+x-13)
            elif 3 <= y <= 6 and 15 <= x < 18:
                plate.append(0)
            else:
                plate.append(add(cell(initial, (x+1) % 32, y+19)))
    data["fight_message"], data["fight_menu"], data["fight_plate"] = message, menu, plate
    data["fight_cursor"] = [add(cell(v, 2, y)) for v in (commands, blink) for y in (2, 3)]
    menu[33], menu[65] = (add(ui(commands, word)) for word in (0x204f, 0x205f))
    data["fight_digits"] = [
        add(ui(initial, 0x2600+(digit//4)*32+(digit % 4)*4+16*half))
        for digit in range(11) for half in range(2)]

    # Two 32x32 OBJs, tile base $4000. Only the enemy is visible.
    enemy = []
    for y in range(8):
        for x in range(4):
            base = 0x4000+32*(x+4*(y//4))+512*(y % 4)
            enemy.append(add(32+c if c else 0 for c in
                             (planar(initial, base, i % 8, i//8) for i in range(64))))
    if len(tiles) > 512:
        raise ValueError("battle UI exceeds two charblocks")
    data["fight_enemy"] = enemy
    data["fight_tiles"] = [n for tile in tiles for n in unpack_from("<32H", tile)]
