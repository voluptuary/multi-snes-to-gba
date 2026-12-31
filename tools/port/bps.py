"""Bounded BPS reader for the US patches and development round trip."""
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
    if size > 0x2000000:
        raise ValueError("Target exceeds 32 MiB")
    metadata = number()
    if pos + metadata > end:
        raise ValueError("Truncated BPS metadata")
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
            if pos + count > end:
                raise ValueError("Truncated BPS literal")
            out.extend(patch[pos:pos + count])
            pos += count
        else:
            delta = number()
            index = mode - 2
            offset = cursors[index] + (delta >> 1) * (-1 if delta & 1 else 1)
            data = source if mode == 2 else out
            if not 0 <= offset < len(data) or (mode == 2 and offset + count > len(source)):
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
    from argparse import ArgumentParser
    from pathlib import Path

    parser = ArgumentParser(description="Apply a BPS patch to a local source image.")
    parser.add_argument("source", type=Path)
    parser.add_argument("patch", type=Path)
    parser.add_argument("output", type=Path, help="new file, must not already exist")
    args = parser.parse_args()
    try:
        result = apply(args.source.read_bytes(), args.patch.read_bytes())
        with args.output.open("xb") as out:
            out.write(result)
    except (OSError, ValueError) as error:
        parser.error(str(error))
