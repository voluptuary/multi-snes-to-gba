"""Capture the user-supplied Japanese launcher background without cartridge layers."""
from ctypes import CDLL, c_uint16, c_int16
from pathlib import Path
from zlib import crc32
from PIL import Image


def capture():
    path = Path("build/inputs/Mother 1+2 (Japan).gba")
    rom = path.read_bytes()
    if crc32(rom) != 0x0a44569c:
        raise ValueError("Frame positions require Mother 1+2 (Japan), CRC 0A44569C")
    core = CDLL("build/test.so")
    if core.gba_open(bytes(path)):
        raise RuntimeError("mGBA could not start the supplied cartridge")
    data = (c_uint16 * 38400)()
    audio = (c_int16 * 4096)()
    pcm = bytearray()

    def advance(record):
        core.gba_frame()
        samples = core.gba_sound(audio, 2048)
        if record:
            for i in range(0, samples*2-3, 4):
                # Downmix the supplied launcher audio to 16,384 Hz mono signed PCM.
                amp = sum(audio[i:i+4])//512
                pcm.append(max(-128,min(127,amp)) & 255)

    def picture():
        core.gba_picture(data)
        image = Image.new("RGB", (240,160))
        image.putdata([((p >> 10)*8, ((p >> 5)&31)*8, (p&31)*8) for p in data])
        return image

    for frame in range(1,521):
        advance(frame >= 170)
        if frame == 300:
            picture().crop((37,10,82,55)).save("build/globe.png")
    display = core.gba_read(0x4000000)
    if display & 65535 != 0x1700:
        raise RuntimeError("Unexpected launcher display mode")
    core.gba_write(0x4000000, (display & 0xffff0000) | 0x100)
    advance(True)
    picture().save("build/checker.png")
    core.gba_write(0x4000000,display)
    length = 14*65536
    for _ in range(3500):
        if len(pcm)>=length:
            break
        advance(True)
    if len(pcm)<length or not any(pcm):
        raise RuntimeError("Missing launcher audio")
    del pcm[length:]
    for i in range(8192):
        for j in (i, length-i-1):
            amp = (pcm[j]^128)-128
            pcm[j] = (amp*i//8192)&255
    Path("build/menu.pcm").write_bytes(pcm + bytes(65536))


if __name__ == "__main__":
    capture()
