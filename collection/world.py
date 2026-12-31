"""Convert the patched games' map data to ARM7-readable tables and GBA tiles."""
from struct import pack, unpack_from


def word(b, p):
    return unpack_from("<H", b, p)[0]


def ptr(b, p):
    return unpack_from("<I", b, p)[0] & 0x3fffff


def immediate_ptr(b, p):
    if b[p] != 0xa9 or b[p+5] != 0xa9:
        raise ValueError(f"Expected pointer loads at {p:x}")
    return word(b,p+1) | ((b[p+6]&63)<<16)


REVERSE = bytes(int(f"{n:08b}"[::-1],2) for n in range(256))


def unpack(b, pos):
    """Offline implementation of the game's HAL graphics decompressor."""
    out = bytearray()
    while b[pos] != 255:
        op, n = divmod(b[pos], 32)
        pos += 1
        if op == 7:
            op, top = divmod(n,4)
            n = top*256+b[pos]
            pos += 1
        n += 1
        if op == 0:
            out.extend(b[pos:pos+n])
            pos += n
        elif op in (1,2):
            out.extend(b[pos:pos+op]*n)
            pos += op
        elif op == 3:
            out.extend((b[pos]+i)&255 for i in range(n))
            pos += 1
        else:
            index = b[pos]*256+b[pos+1]
            pos += 2
            for _ in range(n):
                if not 0 <= index < len(out):
                    raise ValueError(f"Invalid copy at {pos:x}")
                out.append(REVERSE[out[index]] if op==5 else out[index])
                index += -1 if op==6 else 1
        if len(out)>65536:
            raise ValueError("Oversized graphics block")
    return bytes(out)


def tiles(data, depth=4):
    """Transpose planar tile rows to packed native pixels (low nibble first)."""
    result = bytearray()
    for start in range(0,len(data),8*depth):
        for y in range(8):
            row = 0
            for plane in range(depth):
                v = data[start+2*y+(plane//2)*16+plane%2]
                row |= EXPAND[depth][v]<<plane
            result.extend(row.to_bytes(depth,"little"))
    return bytes(result)


EXPAND = {d:[sum(((v>>(7-i))&1)<<(d*i) for i in range(8))
             for v in range(256)] for d in (4,8)}
