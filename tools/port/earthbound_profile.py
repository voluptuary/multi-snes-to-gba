"""US EarthBound engine-family facts, independent of hack name or patch archive."""
from hashlib import sha256
from struct import unpack_from

from tools.disasm.hirom import trace


PROFILE = "earthbound-us-dc9bb451"
# Reset shim and early native init shared by the unheadered USA root and
# compatible patches. This is a layout check, NOT proof of BPS provenance.
INIT_SHA256 = "84eccf92d5d0e09e4d586584b41f9b8c27bf6c69b7c448544b4041148ece5c69"
# VBlank wait returns M16; the transfer/fill helpers return M16/X16.
RETURNS16 = {0xc08756: 0x20, **dict.fromkeys(
    (0xc085b7, 0xc08616, 0xc0862e, 0xc08f15, 0xc08744, 0xc088b1), 0x30)}


def analyze(image):
    if len(image) not in (0x300000, 0x400000) or image[0xffd5] != 0x31:
        raise ValueError("expected a 3 or 4 MiB unheadered FastROM HiROM")
    if (image[0xfffc:0xfffe] != b"\x41\x81" or image[0x8141:0x8147] != bytes.fromhex("18 fb 5c 00 80 c0")
            or sha256(image[0x8000:0x8040]).hexdigest() != INIT_SHA256):
        raise ValueError(f"incompatible {PROFILE} reset layout at $00:8141 / $C0:8000")
    roots = [(unpack_from("<H", image, pos)[0], 0x30) for pos in (0xfffc, 0xffea, 0xffee)]
    if image[0x8518:0x851c] == bytes.fromhex("6c200060"):
        roots.append((0xc0851b, 0))  # default JMP ($0020) callback
    for pos in range(0x9558, 0x95f2, 2):
        target, = unpack_from("<H", image, pos)
        if not 0x8000 <= target < 0xffc0:
            raise ValueError(f"invalid action target ${target:04X} at $80:{pos:04X}")
        roots.append((0x800000 | target, 0))
    return trace(image, roots, RETURNS16, infer_returns=True)
