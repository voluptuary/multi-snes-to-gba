"""Development-only US SNES → standalone GBA BPS round trip. No release output."""
from array import array
from hashlib import sha256
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
from zlib import crc32

from collection.prepare import apply
from tools.port.collection_source import clean_source
from tools.port.menu_probe import MENU_CART


def number(n):
    """BPS uses a biased little-endian integer, with bit 7 marking the end."""
    if n < 0:
        raise ValueError("negative BPS integer")
    encoded = bytearray()
    while n >= 128:
        encoded.append(n & 127)
        n = (n >> 7)-1
    encoded.append(n | 128)
    return encoded


def encode(source, target):
    """Greedy delta with bounded source and earlier-target match indexes."""
    patch = bytearray(b"BPS1")
    patch += number(len(source))+number(len(target))+number(0)
    # A collision only costs compression: compare actual bytes before copying.
    # Sample the source every four bytes, but allow unaligned target matches.
    mask = (1 << 18)-1
    original = array("i", [-1])*(mask+1)
    previous = array("i", [-1])*(mask+1)
    for i in range(0, len(source)-7, 4):
        original[crc32(source[i:i+8]) & mask] = i
    cursors = [0, 0]
    counts = [0]*4

    def emit(mode, count, offset):
        patch.extend(number(((count-1) << 2) | mode))
        counts[mode] += count
        if mode == 1:
            patch.extend(target[offset:offset+count])
        elif mode >= 2:
            delta = offset-cursors[mode-2]
            patch.extend(number(2*abs(delta)+(delta < 0)))
            cursors[mode-2] = offset+count

    pos = literal = 0
    while pos+8 <= len(target):
        anchor = target[pos:pos+8]
        key = crc32(anchor) & mask
        best = 0
        for mode, buf, at in ((0, source, pos), (2, source, original[key]),
                              (3, target, previous[key])):
            if at < 0 or buf[at:at+8] != anchor:
                continue
            # TargetCopy is bytewise, so a repeated pattern can overlap
            # its own destination. Its first byte must have been emitted.
            limit = min(len(buf)-at, len(target)-pos)
            n = 8
            while n < limit and buf[at+n] == target[pos+n]:
                n += 1
            if n > best:
                best, command, offset = n, mode, at
        if not best:
            previous[key] = pos
            pos += 1
            continue
        if literal < pos:
            emit(1, pos-literal, literal)
        emit(command, best, offset)
        for i in range(pos, min(pos+best, len(target)-7)):
            previous[crc32(target[i:i+8]) & mask] = i
        pos += best
        literal = pos
    if literal < len(target):
        emit(1, len(target)-literal, literal)
    patch.extend(pack("<II", crc32(source), crc32(target)))
    patch.extend(pack("<I", crc32(patch)))
    return bytes(patch), dict(zip(("source_read", "target_read", "source_copy", "target_copy"), counts))


def check():
    from tools.port.check_launcher_art import main as replay
    from tools.port.fidelity import Fidelity
    from tools.port.reset_contracts import verified_images

    images = dict(verified_images())
    checks = Fidelity(MENU_CART, images.items())
    checks.path = MENU_CART.parent / "patch-check.fidelity.json"
    with checks, TemporaryDirectory(dir=MENU_CART.parent) as tmp:
        source = clean_source()
        target = MENU_CART.read_bytes()
        patch, counts = encode(source, target)
        if not counts["source_copy"]+counts["source_read"]:
            raise ValueError("BPS must actually read the US source")
        # Decode with the existing SNES patch reader, not the encoder.
        # Only these two files are needed for application; no selector
        # donor, intermediate SNES hacks, or GBA link is an apply input.
        delta = Path(tmp) / "development.bps"
        delta.write_bytes(patch)
        rebuilt = Path(tmp) / "development.gba"
        rebuilt.write_bytes(apply(source, delta.read_bytes()))
        if rebuilt.read_bytes() != target:
            raise ValueError("patched cartridge differs from standalone native link")
        checks.report["development_bps"] = dict(
            source_crc32=f"{crc32(source):08X}", source_sha256=sha256(source).hexdigest(),
            patch_sha256=sha256(patch).hexdigest(), patch_bytes=len(patch),
            target_bytes=len(target), command_bytes=counts)
        print(f"US → GBA: {len(patch)} byte temporary BPS, {len(target)} bytes identical; "
              "booting the applied result")
        replay(checks, images, rebuilt)


if __name__ == "__main__":
    check()
