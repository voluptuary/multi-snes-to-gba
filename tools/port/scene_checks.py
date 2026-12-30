"""Button-only checkpoints shared by the two native collection links."""
from ctypes import c_uint8
from io import BytesIO

from PIL import Image

from tools.port.beginnings_art import AFTER_ROLL, BEDROOM, LAMP, SWIRL
from tools.port.lamp_battle import BATTLE, TARGET
from tools.port.onett_art import DOORS, REEXIT, RETURN, ROOM_SAMPLES, SHOTS, WALK
from tools.port.fidelity import picture


class Playback:
    def __init__(self, gba, checks):
        self.gba = gba
        self.checks = checks

    def advance(self, keys, frames):
        if frames <= 0:
            raise ValueError("scene playback requires a positive frame count")
        self.gba.gba_keys(keys)
        for _ in range(frames):
            self.gba.gba_frame()

    def confirm_review(self, mode, scene):
        # Stop at the first completed GBA field of the scene. No search
        # for a matching picture and no adjustment of later checkpoints.
        for i in range(12):
            self.advance(int(i < 3), 1)
            if self.gba.gba_read(0x04000000) & 0xffff == mode:
                return
        raise ValueError(f"{scene} did not start")

    def title(self):
        checks = self.checks
        name, count = {"ebbr": ("beginnings", 6), "ebgsb": ("giygas", 1)}[checks.game]
        phases = []
        for i in range(count):
            with Image.open(BytesIO(checks.reference(f"{name}-title-{i}.png"))) as ref:
                phases.append(ref.convert("RGB").point(lambda c: c & 248).tobytes())
        for i in range(count+1):
            screen = picture(self.gba)
            if not i:
                if screen.tobytes() not in phases:
                    raise ValueError(f"{name} title does not match any source phase")
                start = phases.index(screen.tobytes())
                if any(screen.getpixel((x, y)) != screen.getpixel((0, 0)) for y in range(160)
                       for x in (0, 1, 2, 3, 236, 237, 238, 239)):
                    raise ValueError(f"{name} title glow touches screen edge")
                checks.preview(f"{name}-title-preview.png", screen)
            phase = (start+i)%count
            checks.check(f"{name}-title", i*10, screen, f"{name}-title-{phase}.png")
            self.advance(0, 10)
        print(f"{name}: title margins and {count} phase(s) verified")

    def onett(self):
        """From review to the idle bedroom. Both native links use this clock."""
        self.confirm_review(0x100, "Onett camera")
        preview = Image.new("RGB", (720, 320))
        frame = SHOTS[0][0]
        palette = self.checks.reference("onett-palette-ref.bin")
        for shot, (start, _, samples, caption) in enumerate(SHOTS):
            # Probe every first-fade plateau and the forced blank around
            # each mode switch, even when the next crop is static.
            levels = {455+8*(14-level)+4: level for level in range(16)} if not shot else {}
            room = ROOM_SAMPLES if shot == 2 else ()
            title = (582, 1413, 2613)[shot]
            modes = {title-1: 128, title: 0x404}
            if shot:
                modes.update({start-1: 128, start: 0x100})
            for target in sorted((*samples, *levels, caption, *room, *modes)):
                self.advance(0, target-frame)
                frame = target
                if target in modes:
                    mode = self.gba.gba_read(0x04000000) & 0xffff
                    if mode != modes[target]:
                        raise ValueError(f"Onett frame {target}: DISPCNT {mode:#x}, expected {modes[target]:#x}")
                    continue
                if target in levels:
                    level = levels[target]
                    actual = (c_uint8 * 512)()
                    self.gba.gba_block(0x05000000, len(actual), actual)
                    if bytes(actual) != palette[512*level:512*(level+1)]:
                        raise ValueError(f"Onett palette mismatch at level {level}")
                    continue
                screen = picture(self.gba)
                self.checks.check("bedroom" if target in room else "onett", target, screen,
                                  f"onett-ref-{target}.png")
                if target in (samples[-2], caption):
                    preview.paste(screen, (shot*240, 160 if target == caption else 0))
        self.checks.preview("onett-preview.png", preview)
        print(f"Onett: 16 palette levels, 24 pan/caption and {len(ROOM_SAMPLES)} bedroom crops matched")

    def bedroom_walk(self):
        walk = Image.new("RGB", (720, 160))
        shots = self.checks.replay(self.gba, WALK, self.advance, (8, 92))
        shots += self.checks.replay(self.gba, RETURN, self.advance, (37,))
        for i, screen in enumerate(shots):
            walk.paste(screen, (240*i, 0))
        self.checks.preview("bedroom-preview.png", walk)
        print(f"Bedroom: D-pad west and reverse matched {len(WALK.samples)+len(RETURN.samples)} crops")

    def upstairs(self):
        preview = Image.new("RGB", (720, 160))
        for i, screen in enumerate(self.checks.replay(self.gba, DOORS, self.advance, (238, 300, 444))):
            preview.paste(screen, (240*i, 0))
        self.checks.preview("upstairs-preview.png", preview)
        self.checks.replay(self.gba, REEXIT, self.advance)
        print(f"Upstairs: first exit, lights, return and lit exit matched "
              f"{len(DOORS.samples)+len(REEXIT.samples)} source crops")

    def beginnings_roll(self):
        self.confirm_review(0x700, "Beginnings intro")
        timing = list(map(int, self.checks.reference("intro-timing.txt").split()))
        if len(timing) != 31 or timing[-1]-timing[0] != 3881:
            raise ValueError("unexpected source intro duration")
        elapsed = different = 0
        preview = Image.new("RGB", (720, 160))
        for line in range(1, 30):
            target = timing[line]-timing[0]+1
            self.advance(0, target-elapsed)
            elapsed = target
            screen = picture(self.gba)
            different += self.checks.check("ebbr-roll", target, screen, f"intro-ref-{line}.png")
            if line in (2, 5, 14):
                preview.paste(screen, ((2, 5, 14).index(line)*240, 0))
        self.checks.preview("intro-preview.png", preview)
        # Stop immediately before the first completed frame after $C4:9E58.
        self.advance(0, timing[-1]-timing[0]-1-elapsed)
        print(f"Beginnings: 29 source crops, {different} one-step color differences")
        shots = self.checks.replay(self.gba, AFTER_ROLL, self.advance, (314,))
        shots += self.checks.replay(self.gba, BEDROOM, self.advance, (20, 92))
        for i, screen in enumerate(shots):
            preview.paste(screen, (240*i, 0))
        self.checks.preview("beginnings-room-preview.png", preview)
        print(f"Beginnings: {len(AFTER_ROLL.samples)} transition and "
              f"{len(BEDROOM.samples)} bedroom frames matched")
        shots = self.checks.replay(self.gba, LAMP, self.advance, (32, 198, 248))
        for i, screen in enumerate(shots):
            preview.paste(screen, (240*i, 0))
        self.checks.preview("beginnings-lamp-preview.png", preview)
        print(f"Beginnings: {len(LAMP.samples)} door and Haunted Lamp frames matched")
        shots = self.checks.replay(self.gba, SWIRL, self.advance, (10, 22, 32))
        for i, screen in enumerate(shots):
            preview.paste(screen, (240*i, 0))
        self.checks.preview("beginnings-swirl-preview.png", preview)
        print(f"Beginnings: {len(SWIRL.samples)} encounter transition frames matched")
        shots = self.checks.replay(self.gba, BATTLE, self.advance, (28, 75, 130))
        for i, screen in enumerate(shots):
            preview.paste(screen, (240*i, 0))
        self.checks.preview("beginnings-battle-preview.png", preview)
        print(f"Beginnings: {len(BATTLE.samples)} Haunted Lamp battle frames matched")
        self.checks.replay(self.gba, TARGET, self.advance)
        print(f"Beginnings: {len(TARGET.samples)} Bash and Check targeting frames matched")
        self.advance(2, 3)  # development exit to party preview
        self.advance(0, 12)
