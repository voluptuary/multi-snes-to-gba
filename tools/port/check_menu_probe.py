"""Run the test-only standalone menu with synthetic in-memory SRAM."""
from ctypes import CDLL, c_uint8
import subprocess
import sys

from tools.port.menu_probe import BUILD, ROOT, PROBE_CART
from tools.port.menu_art import verified_images, suggestions
from tools.port.fidelity import Fidelity, picture

ENGINE = 0x08000000
SAVE = 0x0e000000


def custom_house_reference():
    """Capture the verified patch's full-width name through actual inputs."""
    from tools.emu.frontend import Emulator

    emu = Emulator(str(ROOT / "build/collection/ebgsb/rebuilt.sfc"), render=True)
    try:
        keys = {900: "a", 970: "a", 1040: "a", 1110: "a"}
        for pc in (0xc1ec04, 0xc1fac0, 0xc1ff2a):
            emu.watch(pc)
        while emu.frame < 6200:
            hit = emu.step("start" if emu.frame < 790 and emu.frame % 30 < 4
                           else keys.get(emu.frame, 0))
            if not hit:
                continue
            if hit.pc == 0xc1ec04:
                # Wake the editor, then enter six As without a trailing NUL.
                keys.update({emu.frame+140+i*30: "a" for i in range(7)})
                keys[emu.frame+420] = "start"
            elif hit.pc == 0xc1fac0:
                keys[emu.frame+200] = "a"
            else:
                if emu.read(0x7eb630, 6) != bytes([0x71])*6:
                    raise ValueError("source did not accept the full custom name")
                emu.unwatch()
                for _ in range(2781):
                    emu.step(0)
                return emu.image().crop((8, 32, 248, 192))
        raise ValueError("custom-name source trace timed out")
    finally:
        emu.close()


def run(checks, images, retained=None):
    probe = PROBE_CART.read_bytes()
    gba = CDLL(str(ROOT / "build/test.so"))
    if gba.gba_open(bytes(PROBE_CART)):
        raise RuntimeError("mGBA could not open the development image")

    def read(address, size):
        buf = (c_uint8 * size)()
        gba.gba_block(address, size, buf)
        return bytes(buf)

    def advance(keys, frames):
        if frames < 0:
            raise ValueError("scene checkpoint out of order")
        gba.gba_keys(keys)
        for _ in range(frames):
            gba.gba_frame()

    def press(key):
        advance(key, 3)
        advance(0, 5)

    def title_screen(game):
        from PIL import Image

        phases = []
        name = "giygas" if game else "beginnings"
        for i in range(1 if game else 6):
            with Image.open(checks.reference(f"{name}-title-{i}.png")) as ref:
                phases.append(ref.convert("RGB").point(lambda c: c & 248).tobytes())
        for i in range(len(phases)+1):
            screen = picture(gba)
            if not i:
                if screen.tobytes() not in phases:
                    raise ValueError(f"{name} title does not match any source phase")
                start = phases.index(screen.tobytes())
                if any(screen.getpixel((x, y)) != screen.getpixel((0, 0)) for y in range(160)
                       for x in (0, 1, 2, 3, 236, 237, 238, 239)):
                    raise ValueError(f"{name} title glow touches screen edge")
                screen.save(BUILD / f"{name}-title-preview.png")
            phase = (start+i)%len(phases)
            checks.check(f"{name}-title", i*10, screen, f"{name}-title-{phase}.png")
            advance(0, 10)
        print(f"{name}: title margins and {len(phases)} phase(s) verified")

    def upstairs():
        from PIL import Image
        from tools.port.onett_art import DOORS

        # The custom-name run is still on the house caption. Wait for
        # control, then drive the actual D-pad through both doorways.
        advance(0, 1250)
        preview = Image.new("RGB", (720, 160))
        for i, screen in enumerate(checks.replay(gba, DOORS, advance, (238, 300, 444))):
            preview.paste(screen, (240*i, 0))
        preview.save(BUILD / "upstairs-preview.png")
        print("Upstairs: bedroom exit, lights and return matched eight source crops")

    def intro():
        from PIL import Image

        # Synchronize to the first Mode 0 VBlank, not the duration of
        # party initialization or the preceding Mode 4 page flip.
        for i in range(12):
            advance(int(i < 3), 1)
            if gba.gba_read(0x04000000) & 0xffff == 0x700:
                break
        else:
            raise ValueError("Beginnings intro did not start")
        timing = list(map(int, checks.reference("intro-timing.txt").read_text().split()))
        if len(timing) != 31 or timing[-1]-timing[0] != 3881:
            raise ValueError("unexpected source intro duration")
        elapsed = different = 0
        preview = Image.new("RGB", (720, 160))
        for line in range(1, 30):
            target = timing[line]-timing[0]+1
            advance(0, target-elapsed)
            elapsed = target
            screen = picture(gba)
            # Only this screen uses hardware additive blending after quantization.
            different += checks.check("ebbr-roll", target, screen, f"intro-ref-{line}.png")
            if line in (2, 5, 14):
                preview.paste(screen, ((2, 5, 14).index(line)*240, 0))
        preview.save(BUILD / "intro-preview.png")
        advance(0, timing[-1]-timing[0]+24-elapsed)
        print(f"Beginnings: 29 source crops, {different} one-step color differences")

    def onett():
        from PIL import Image
        from tools.port.onett_art import SHOTS, ROOM_SAMPLES, WALK, RETURN

        for i in range(12):
            advance(int(i < 3), 1)
            if gba.gba_read(0x04000000) & 0xffff == 0x100:
                break
        else:
            raise ValueError("Onett camera did not start")
        preview = Image.new("RGB", (720, 320))
        # The first visible Mode 0 frame is the first camera sample.
        frame = SHOTS[0][0]
        palette = checks.reference("onett-palette-ref.bin").read_bytes()
        for shot, (start, _, samples, caption) in enumerate(SHOTS):
            # Sample the middle of every fade-out plateau and forced
            # blank before the caption replaces palette entries 0 and 1.
            levels = {455+8*(14-level)+4: level for level in range(16)} if not shot else {}
            room = ROOM_SAMPLES if shot == 2 else ()
            # Catch a missed VBlank even when the next crop is static.
            title = (582, 1413, 2613)[shot]
            modes = {title-1: 128, title: 0x404}
            if shot:
                modes.update({start-1: 128, start: 0x100})
            for target in sorted((*samples, *levels, caption, *room, *modes)):
                advance(0, target-frame)
                frame = target
                if target in modes:
                    mode = gba.gba_read(0x04000000) & 0xffff
                    if mode != modes[target]:
                        raise ValueError(f"Onett frame {target}: DISPCNT {mode:#x}, expected {modes[target]:#x}")
                    continue
                if target in levels:
                    level = levels[target]
                    if read(0x05000000, 512) != palette[512*level:512*(level+1)]:
                        raise ValueError(f"Onett palette mismatch at level {level}")
                    continue
                screen = picture(gba)
                checks.check("bedroom" if target in room else "onett", target, screen,
                             f"onett-ref-{target}.png")
                if target in (samples[-2], caption):
                    preview.paste(screen, (shot*240, 160 if target == caption else 0))
        preview.save(BUILD / "onett-preview.png")
        # Branch from idle, cross the wrapped west screen block, stop,
        # and reverse. No injected coordinates or forced camera movement.
        walk = Image.new("RGB", (720, 160))
        shots = checks.replay(gba, WALK, advance, (8, 92))
        shots += checks.replay(gba, RETURN, advance, (37,))
        for i, screen in enumerate(shots):
            walk.paste(screen, (240*i, 0))
        walk.save(BUILD / "bedroom-preview.png")
        press(2)
        advance(0, 12)
        print(f"Bedroom: D-pad west and reverse matched {len(WALK.samples)+len(RETURN.samples)} crops")
        print(f"Bedroom: {len(ROOM_SAMPLES)} sleep, impact and dismount crops matched")
        print("Onett: 16 palette levels and 24 pan/caption crops matched")

    def label(x, y, text):
        # Decode the source glyphs independently of the packed native font.
        mode = gba.gba_read(0x04000000)
        if mode & 0x487 != 0x404:
            raise ValueError("file menu not visible")
        page = 0x0600a000 if mode & 16 else 0x06000000
        raw = read(page+y*240, 16*240)
        palette = read(0x05000000, 512)
        for c in text:
            i = ord(c)-32
            width = image[widths+i]+1
            for j, bits in enumerate(image[font+i*32:font+i*32+16]):
                for dx in range(width):
                    p = raw[j*240+x+dx]*2
                    ink = int.from_bytes(palette[p:p+2], "little") in (31710, 24542)
                    if ink != bool(~bits & (128 >> dx)):
                        raise ValueError(f"{game}: expected {text!r}, {c!r} at {x},{y} pixel {dx},{j}")
            x += width

    if read(ENGINE, len(probe)) != probe:
        raise ValueError("mapped probe differs from cartridge")
    prefix = bytes(range(1, 21))
    fixture = bytearray(b"\xa5" * 32768)
    for game, stride in enumerate((0x550, 0x500)):
        start = game * 8192
        occupied = bytearray(prefix.ljust(stride, b"\0"))
        offset = 0x51 if game else 0x4a
        occupied[offset] = 1
        occupied[0x1c] = 1
        occupied[0x1e + (offset & 1)] = 1
        fixture[start:start+6*stride] = occupied*2 + prefix.ljust(stride, b"\0")*4
        fixture[start+8190:start+8192] = (0x493 if game else 0x530).to_bytes(2, "little")
    if retained is not None:
        if len(retained) != len(fixture):
            raise ValueError("incomplete SRAM snapshot")
        fixture[:] = retained
    for i, byte in enumerate(fixture):
        gba.gba_write8(SAVE+i, byte)
    seen = set()
    for attempt in range(2):
        advance(0, 520)
        if attempt:
            advance(64, 3)
            advance(0, 70)
        press(1)
        advance(0, 20)
        # SRAM is byte-wide: a 32-bit bus read replicates the byte.
        game = read(SAVE+0x7f0c, 1)[0]
        if game not in (0, 1) or game in seen:
            raise ValueError("wrong launcher choice")
        seen.add(game)
        title = ("ebbr", "ebgsb")[game]
        image = images[title]
        checks.select(title)
        widths, font = [int.from_bytes(image[p:p+4], "little") & 0x3fffff
                        for p in (0x3f054, 0x3f058)]
        stride = (0x550, 0x500)[game]
        blank = prefix.ljust(stride, b"\0")
        start = game*8192
        # Check both copies of the original selector preference format.
        fixture[0x7f00:0x7f20] = (b"MOTSEL128\x02\0\0"+game.to_bytes(4, "little"))*2
        if read(SAVE, 32768) != fixture:
            raise ValueError("launcher changed synthetic SRAM")
        for i, byte in enumerate(prefix):
            gba.gba_write8(0x02034000+i, byte)
        seed = bytearray(80)
        seed[6::20] = bytes([1, 1, 1, 3])
        seed[68] = 42
        growth = bytes([10]*7 + [6]*4) + (100).to_bytes(4, "little")
        for i, byte in enumerate(seed+growth):
            gba.gba_write8(0x02034040+i, byte)
        gba.gba_write(0x02034020, 0x45424d50)
        title_screen(game)
        press(1 if retained is not None else 8)
        advance(0, 30)
        label(28, 41, "Start New Game")
        if retained is not None:
            label(28, 11, "Start New Game")
            label(80, 26, "Level:")
            if read(SAVE, 32768) != fixture:
                raise ValueError("retained records changed on restart")
            press(2)
            print(f"choice {game}: fresh mGBA process retained all three rows")
            continue
        label(80, 11, "Level:")
        label(28, 26, "Start New Game")
        press(1)
        press(16)
        label(96, 65, "Copy")
        press(1)
        press(1)
        fixture[start+2*stride:start+4*stride] = fixture[start:start+2*stride]
        label(80, 26, "Level:")
        if read(SAVE, 32768) != fixture:
            raise ValueError("unexpected changes after Copy")
        for key in (1, 16, 16, 1):
            press(key)
        label(44, 92, "Are you sure you want to delete?")
        press(128)
        press(1)
        fixture[start:start+2*stride] = blank*2
        label(28, 11, "Start New Game")
        if read(SAVE, 32768) != fixture:
            raise ValueError("unexpected changes after Delete")

        def settings(slot, speed, sound, window):
            for copy in range(2):
                base = start + (2*slot+copy)*stride
                record = memoryview(fixture)[base:base+stride]
                record[0xe1], record[0xe2], record[0x1f8] = speed, sound, window
                parity = 0
                for i in range(32, stride, 2):
                    parity ^= int.from_bytes(record[i:i+2], "little")
                record[28:30] = (sum(record[32:]) & 65535).to_bytes(2, "little")
                record[30:32] = parity.to_bytes(2, "little")
            if read(SAVE, 32768) != fixture:
                raise ValueError(f"wrong settings or unrelated write: {game}/{slot}")

        press(1)
        label(16, 84, "Please select text speed.")
        label(24, 114, "Medium")
        press(1)
        settings(0, 2, 0, 0)
        label(66, 97, "Please select sound setting.")
        press(1)
        settings(0, 2, 1, 0)
        label(128, 105, "Strawberry flavor" if game else "Tuna flavor")
        press(2)
        settings(0, 2, 1, 1)
        for key in (2, 2):
            press(key)
        label(28, 11, "Start New Game")
        for key in (1, 64, 64, 1, 64, 1, 64, 1):
            press(key)
        settings(0, 3, 2, 5)
        label(16, 135, "Don't Care")
        press(8)
        page = 0x0600a000 if gba.gba_read(0x04000000) & 16 else 0x06000000
        before = read(page, 38400)
        advance(64, 2)
        after = read(page, 38400)
        changed = {i for i, (a, b) in enumerate(zip(before, after)) if a != b}
        arrows = {(y+3+j)*240+10+i for y in (49, 135)
                  for i in range(4) for j in range(i, 8-i)}
        if changed != arrows:
            raise ValueError("keyboard Up failed to update only the two cursors")
        advance(0, 2)
        for key in (64, 16, 1, 128, 128, 1):
            press(key)
        label(40, 13, "b")
        press(2)
        press(32)
        defaults = suggestions(title, image)
        names = []
        for field in (range(7) if game else (0, 1, 2, 3, 5)):
            press(64)
            for choice in range(8):
                press(1)
                p = field*70+(choice % 7)*10
                value = "".join(chr(c-48) for c in defaults[p:p+10] if c)
                label(40, 13, value)
            names.append(value)
            press(8)
        label(32, 134, "Are you sure?")
        if game:
            onett()
        else:
            intro()
        label(21, 128, "Gameplay not ported.")
        label(24, 36, names[0])
        label(130, 36, "30")
        label(158, 36, "10")
        label(164, 74, "0")
        label(106, 93, "3")
        label(200, 93, "42")
        press(2)
        # A second confirmation after completion must reset the scene,
        # and a held B must not dismiss the preview too.
        press(1)
        if gba.gba_read(0x04000000) & 0xffff != (0x100 if game else 0x700):
            raise ValueError("scene restart failed")
        press(2)
        label(21, 128, "Gameplay not ported.")
        press(2)
        for i, value in enumerate(names[:4]):
            label(49, 12+29*i, value)
        label(148, 56 if game else 27, names[5 if game else 4])
        if game:
            label(154, 12, names[4])
            label(166, 100, names[6])
            # Choose Nope, replace the default name and retain the other
            # fields. Exercise the actual caption substitution on replay.
            press(16)
            press(1)
            for _ in names[0]:
                press(2)
            names[0] = "AAAAAA"
            for _ in names[0]:
                press(1)
            for _ in names:
                press(8)
            label(49, 12, names[0])
            press(1)
            advance(0, 2625)
            checks.check("custom-house", 2780, picture(gba), custom_house_reference(),
                         live_source="ebgsb")
            upstairs()
            press(2)
            label(24, 36, names[0])
            press(2)
            print("Onett: custom six-byte house caption matched source")
        if read(SAVE, 32768) != fixture:
            raise ValueError("naming wrote to SRAM before acceptance")
        press(2)
        for value in reversed(names):
            for _ in range(len(value)+1):
                press(2)
        label(128, 77, "Plain flavor")
        for key in (2, 2, 2):
            press(key)
        label(28, 11, "Start New Game")
        for key in (128, 1, 16, 16, 16, 1):
            press(key)
        label(16, 84, "Please select text speed.")
        press(2)
        label(48, 65, "Continue")
        for key in (16, 16, 16, 1, 64, 1, 128, 1, 128, 1):
            press(key)
        settings(1, 1, 2, 2)
        label(28, 11, "Start New Game")
        press(2)
        print(f"choice {game}: opening, copy, delete, new and occupied setup, exit passed")
    if retained is None:
        checks.verify_coverage()
        # Fresh process: carry over only the cartridge bus snapshot. No
        # machine state, EWRAM or on-disk save can supply menu contents.
        subprocess.run([sys.executable, "-m", "tools.port.check_menu_probe", "--restart"],
                       input=read(SAVE, 32768), check=True, cwd=ROOT)


if __name__ == "__main__":
    images = dict(verified_images())
    checks = Fidelity(PROBE_CART, images.items())
    if sys.argv[1:] == ["--restart"]:
        run(checks, images, sys.stdin.buffer.read())
    else:
        with checks:
            run(checks, images)
