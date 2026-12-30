from ctypes import CDLL, c_int16, c_uint8
from hashlib import sha256
from struct import unpack
from subprocess import check_output

from tools.port.launcher_art import OUT, ROOT, selector_assets
from tools.port.routine_probe import ProbeError, comparison_report

FRAME = 280896
SAMPLES = 304


def boot():
    base = OUT / "audio-probe"
    image = bytearray(base.with_suffix(".bin").read_bytes())
    image[4:160] = next(selector_assets())
    image[160:178] = b"PCM PROBE   BECE00"
    image[189] = -(sum(image[160:189])+25) & 255
    rom = base.with_suffix(".gba")
    rom.write_bytes(image.ljust(32768, b"\xff"))
    symbols = check_output(["arm-none-eabi-nm", base.with_suffix(".elf")], text=True)
    addresses = {name: int(address, 16) for address, kind, name in
                 (line.split() for line in symbols.splitlines()) if kind == "B"}
    gba = CDLL(str(ROOT / "build/test.so"))
    if gba.gba_open(bytes(rom)):
        raise ProbeError("mGBA could not open audio probe")
    return gba, addresses, sha256(rom.read_bytes()).hexdigest()


def reference(mode: int, frame: int) -> tuple[bytes, bytes]:
    seed = 1
    channels = [[0]*SAMPLES for _ in range(2)]
    for voice in range(8):
        pcm = []
        for _ in range(256):
            seed = (1664525*seed+1013904223) & 0xffffffff
            pcm.append((seed >> 24 ^ 128)-128)
        for i in range(SAMPLES):
            index = ((frame*SAMPLES+i)*(32768+7439*voice) >> 16) % 256
            if mode != 2:
                channels[0][i] += pcm[index]*(72-8*voice)
            if mode != 1:
                channels[1][i] += pcm[index]*(16+8*voice)
    if mode == 4:
        channels[0] = [(a+b)//2 for a, b in zip(*channels)]

    def clip(row):
        return bytes(max(-128, min(127, sample//256)) & 255 for sample in row)

    return clip(channels[0]), clip(channels[1])


def check(report):
    gba, addr, report["sha256"] = boot()
    output = (c_int16*4096)()

    def advance(keys):
        gba.gba_keys(keys)
        gba.gba_frame()
        count = gba.gba_sound(output, 2048)
        return output[:2*count:2], output[1:2*count:2]

    def read(address, size):
        block = (c_uint8*size)()
        gba.gba_block(address, size, block)
        return bytes(block)

    for _ in range(8):
        advance(0)
    for i in range(4):
        for j in range(0, 32, 4):
            gba.gba_write(addr["audio_frames"]+336*i+SAMPLES+j, 0x7f7f7f7f)
    for mode, name in enumerate(("left", "right", "stereo", "mono"), 1):
        for _ in range(16):
            advance(mode)
        previous = None
        peaks = [0, 0]
        pairs = 0
        for _ in range(64):
            left, right = advance(mode)
            active, frame, cycles, late = unpack("<4I", read(addr["audio_stats"], 16))
            if (active != mode or not frame or late or not 0 < cycles < FRAME
                    or (previous is not None and frame != previous+1)):
                raise ProbeError(f"{name}: mode={active} frame={frame} after {previous}, "
                                 f"peak={cycles} cycles, late={late}")
            previous = frame
            sample = addr["audio_frames"]+(frame & 1)*672
            for i, expected in enumerate(reference(mode, frame)):
                if mode == 4 and i:
                    continue
                if read(sample+336*i, SAMPLES) != expected:
                    raise ProbeError(f"{name}: incorrect PCM channel {i} at frame {frame}")
            pairs += len(left)
            if len(left) not in (548, 552) or len(left) != len(right):
                raise ProbeError(f"{name}: {len(left)} output pairs at frame {frame}")
            for i, channel in enumerate((left, right)):
                peaks[i] = max(peaks[i], max(map(abs, channel)))
            if mode == 4 and left != right:
                raise ProbeError(f"mono outputs differ at frame {frame}")
            if mode == 3 and left == right:
                raise ProbeError(f"stereo collapsed at frame {frame}")
        if pairs != 64*FRAME//512:
            raise ProbeError(f"{name}: unexpected output cadence {pairs}")
        if any(peak > 1 if mode == 2-i else peak <= 512 for i, peak in enumerate(peaks)):
            raise ProbeError(f"{name}: incorrect stereo routing, peaks={peaks}")
        report[name] = dict(frames=64, pairs=pairs, peak_cycles=cycles, late=late, channel_peaks=peaks)
        print(f"{name}: 64 frames, worst mix {cycles} cycles ({cycles/FRAME:.1%}), peaks {peaks}")
    for _ in range(16):
        left, right = advance(0)
    for i in range(4):
        if read(addr["audio_frames"]+336*i+SAMPLES, 32) != b"\x7f"*32:
            raise ProbeError("mixer wrote outside a 304-sample buffer")
    if (any(gba.gba_read(a) & 0x80000000 for a in (0x040000c4, 0x040000d0))
            or gba.gba_read(0x04000100) & 0x800000 or max(map(abs, left+right)) > 1):
        raise ProbeError("audio transport still active after stop")


if __name__ == "__main__":
    with comparison_report(OUT / "audio-probe.json") as result:
        check(result)
