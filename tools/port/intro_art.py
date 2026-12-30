"""Convert EBBR's two scrolling tile layers and static typeset lines for Mode 0."""
from collections import Counter
from struct import unpack_from

from tools.port.beginnings_art import first_room


def layer(vram, index, count):
    # $C4:7370: SNES tile bases 0/$1000 and maps $5800/$5C00 (words).
    # Share GBA charblock 0. Leave space before the second tile set.
    tiles = []
    for i in range(count):
        for y in range(8):
            p = index*8192 + i*32 + y*2
            planes = [vram[p+j] for j in (0, 1, 16, 17)]
            row = [sum(((b >> (7-x)) & 1) << n for n, b in enumerate(planes))
                   for x in range(8)]
            tiles.extend(row)
    entries = []
    for word in unpack_from("<1024H", vram, 0xb000+index*2048):
        if (word & 1023) >= count:
            raise ValueError("scene tile out of range")
        entries.append((word & 1023) + index*128 + ((word >> 14) << 10) + (index << 12))

    def pixel(x, y):
        entry = entries[((y & 255)//8)*32 + (x & 255)//8]
        dx = (x & 7) ^ (7 if entry & 1024 else 0)
        dy = (y & 7) ^ (7 if entry & 2048 else 0)
        return tiles[((entry & 1023)-index*128)*64+dy*8+dx]

    return tiles, entries, pixel


def pack(pixels):
    return [a | b << 4 | c << 8 | d << 12 for a, b, c, d in zip(*[iter(pixels)]*4)]


def backgrounds(emu):
    stars, near, star = layer(emu.vram, 0, 69)
    clouds, far, cloud = layer(emu.vram, 1, 233)
    # Frame 81, fully faded in. Sample each palette only where the
    # other layer contributes black, not from additive overlaps.
    samples = [Counter() for _ in range(32)]
    for i, (r, g, b) in enumerate(emu.image().getdata()):
        x, y = i % 256 + 10, i // 256
        a, b2 = star(x, y-4), cloud(x, y-9)
        color = (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)
        if b2 == 15:
            samples[a][color] += 1
        if not a:
            samples[16+b2][color] += 1
    if any(not samples[c] for c in set(stars) | {16+c for c in clouds}):
        raise ValueError("missing unblended scene color")
    palette = [s.most_common(1)[0][0] if s else 0 for s in samples]
    return dict(stars=pack(stars), clouds=pack(clouds), maps=near+far,
                colors=palette+[0, 31 | 31 << 5 | 27 << 10])


def scene_header(emu, image, path):
    # No dynamic substitutions in this patch. Keep only two rows of
    # transparent 4bpp text tiles per line, never composited frames.
    script = image[0x38ad64:0x38af3d]
    lines = script[:-1].split(b"\x09")
    if (script[-1] or len(lines) != 31 or lines[0] or lines[-1]
            or any(s and (s[:2] != b"\x01\x0c" or min(s[2:]) < 80) for s in lines)):
        raise ValueError("unexpected $F8:AD64 scene layout")
    emu.unwatch()
    emu.watch(0xc49d6a)
    for i in range(450):
        if emu.step("a" if i == 200 else 0):
            break
    else:
        raise ValueError("scene not reached")
    start = emu.frame
    emu.unwatch()
    emu.watch(0xc49df3)
    emu.watch(0xc49e58)
    emu.watch(0xc49d65)
    data, rows, starts, offsets = {}, [], [], []
    double = []
    ticks = previous = 0
    sample = None
    while emu.frame-start < 4100:
        hit = emu.step(0)
        elapsed = emu.frame-start
        if not hit:
            if elapsed == 81:
                data = backgrounds(emu)
            if sample is not None and elapsed == starts[-1]+2:
                # The image at the watchpoint may still be one pixel behind.
                # Sample after a complete display frame, before the next pixel.
                frame = emu.image()
                if sample:
                    frame.crop((8, 32, 248, 192)).save(path.with_name(f"intro-ref-{sample}.png"))
                if sample >= 5:
                    im = frame.load()
                    mask = [int(im[x+dx, 104+dy] == (255, 255, 222))
                            for top in (0, 8) for x in range(0, 256, 8)
                            for dy in range(top, top+8) for dx in range(8)]
                    if bool(lines[sample-4]) != any(mask):
                        raise ValueError("missing or unexpected text line")
                    rows.extend(pack(mask))
                sample = None
            continue
        if hit.pc == 0xc49d65:
            ticks += 1
            # One pair of updates can share a frame, including on the
            # second frame of a segment. Store its timestamp, not a bitmap.
            if ticks > 1 and elapsed == previous and not double[-1]:
                double[-1] = elapsed
            if elapsed != starts[-1]+ticks-1-bool(double[-1]):
                raise ValueError("unexpected scroll cadence")
            previous = elapsed
            continue
        y = int.from_bytes(emu.read(0x7e003b, 2), "little")
        if y != len(starts)*32 or (starts and ticks != 128):
            raise ValueError("unexpected scene pitch")
        ticks = 0
        sample = len(starts)
        starts.append(elapsed)
        if hit.pc == 0xc49e58:
            break
        double.append(0)
        offsets.append(int.from_bytes(emu.read(emu.regs()["d"]+6, 2), "little"))
    if (len(starts) != 31 or len(double) != 30 or not data
            or len(rows) != 25*1024 or any(lines[26:])):
        raise ValueError("incomplete opening scene")
    if offsets != [0xad65+i for i, c in enumerate(script) if c == 9]:
        raise ValueError("intro command offsets differ from patch")
    path.with_name("intro-timing.txt").write_text(" ".join(map(str, starts)))
    # Remaining blank rows flush the rolling eight-line cache.
    text = rows + [0]*(5*1024)
    if len(text) != 30*1024:
        raise ValueError("intro text must be 30 rows of 1024 halfwords")
    line_rows = [text[i:i+1024] for i in range(0, len(text), 1024)]
    # Deduplicate complete rows deterministically in first-use order.
    unique, line_offsets, first = [], [], {}
    for row in line_rows:
        key = tuple(row)
        if key not in first:
            first[key] = len(unique)*1024
            unique.append(row)
        line_offsets.append(first[key])
    pool = [value for row in unique for value in row]
    for off in line_offsets:
        if off % 1024 or off > 0xFFFF or off + 1024 > len(pool):
            raise ValueError("invalid intro line offset")
    for i, row in enumerate(line_rows):
        if pool[line_offsets[i]:line_offsets[i]+1024] != row:
            raise ValueError("intro line reconstruction mismatch")
    data.update(lines=pool, line_offsets=line_offsets, starts=starts,
                offsets=offsets, double=double)
    first_room(emu, image, path, data)
    with path.open("w") as out:
        for key, values in data.items():
            bits = 8 if key == "collision" else 16
            out.write(f"static const uint{bits}_t intro_{key}[] = {{")
            out.write(",".join(map(str, values))+"};\n")
