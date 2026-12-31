"""Prepare independent SNES inputs in build/ from the two local archives."""
from getpass import getpass
from pathlib import Path
from sys import argv
from zipfile import ZipFile
from zlib import crc32


def apply(source, patch):
    if patch[:4] != b"BPS1" or len(patch) < 19:
        raise ValueError("Invalid BPS header")
    for data, offset in [(patch[:-4], -4), (source, -12)]:
        if crc32(data) != int.from_bytes(patch[offset:][:4], "little"):
            raise ValueError("Patch or source checksum mismatch")
    pos = 4
    end = len(patch) - 12

    def number():
        nonlocal pos
        n, shift = 0, 1
        while pos < end and shift <= 1 << 35:
            byte = patch[pos]
            pos += 1
            n += (byte & 127) * shift
            if byte & 128:
                return n
            shift <<= 7
            n += shift
        raise ValueError("Invalid BPS integer")

    if number() != len(source):
        raise ValueError("Wrong source size")
    size = number()
    if size > 0x800000:
        raise ValueError("Unexpected SNES image size")
    metadata = number()
    pos += metadata
    out = bytearray()
    cursors = [0, 0]
    while pos < end:
        command = number()
        mode, count = command & 3, (command >> 2) + 1
        start = len(out)
        if start + count > size:
            raise ValueError("Output overflow")
        if mode == 0:
            out.extend(source[start:start + count])
        elif mode == 1:
            out.extend(patch[pos:pos + count])
            pos += count
        else:
            delta = number()
            index = mode - 2
            offset = cursors[index] + (delta >> 1) * (-1 if delta & 1 else 1)
            data = source if mode == 2 else out
            if not 0 <= offset < len(data):
                raise ValueError("Invalid copy offset")
            # TargetCopy may read bytes written by the same command.
            for i in range(offset, offset + count):
                out.append(data[i])
            cursors[index] = offset + count
        if len(out) != start + count:
            raise ValueError("Short BPS copy")
    if pos != end or len(out) != size or crc32(out) != int.from_bytes(patch[-8:-4], "little"):
        raise ValueError("Target verification failed")
    return out


if __name__ == "__main__":
    with ZipFile(argv[1]) as archive:
        source = archive.read("EarthBound (USA).sfc", pwd=getpass("ZIP password: ").encode())
    Path("build").mkdir(exist_ok=True)
    with ZipFile(argv[2]) as patches:
        for name in ("01 EBBR.bps", "02 EBGSB.bps"):
            image = apply(source, patches.read(name))
            path = Path("build") / Path(name).with_suffix(".sfc")
            path.write_bytes(image)
            print(path, len(image), f"{crc32(image):08X}")
