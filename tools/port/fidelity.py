"""Host-only input replays and frame-locked SNES ↔ GBA scene comparisons."""
from ctypes import c_uint16
from dataclasses import dataclass
from hashlib import sha256
import json

from PIL import Image, ImageChops


@dataclass(frozen=True)
class Route:
    """Relative to a known scene entry. Tick zero is the first input frame."""
    name: str
    segments: tuple  # (frame count, SNES button string), empty string = idle
    samples: tuple

    def steps(self):
        bits = {"a": 1, "b": 2, "select": 4, "start": 8, "right": 16,
                "left": 32, "up": 64, "down": 128, "r": 256, "l": 512}
        length = sum(n for n, _ in self.segments)
        if (not self.samples or tuple(sorted(set(self.samples))) != self.samples
                or self.samples[0] < 0 or self.samples[-1] >= length):
            raise ValueError(f"{self.name}: invalid replay checkpoints")
        tick = 0
        for count, buttons in self.segments:
            if count <= 0:
                raise ValueError(f"{self.name}: invalid input duration")
            keys = 0
            for key in buttons.split("+") if buttons else ():
                keys |= bits[key]
            for _ in range(count):
                yield tick, buttons or 0, keys
                tick += 1

    def capture(self, emu, folder):
        for tick, buttons, _ in self.steps():
            emu.step(buttons)
            if tick in self.samples:
                emu.image().crop((8, 32, 248, 192)).save(folder / f"{self.name}-ref-{tick}.png")


def picture(gba):
    # gba_picture exports 0RRRRRGGGGGBBBBB, not GBA palette byte order.
    pixels = (c_uint16 * 38400)()
    gba.gba_picture(pixels)
    screen = Image.new("RGB", (240, 160))
    screen.putdata([((p >> 10)*8, (p >> 5 & 31)*8, (p & 31)*8) for p in pixels])
    return screen


class Fidelity:
    """One local report per link. Comparisons never search adjacent frames."""
    def __init__(self, rom):
        self.folder = rom.parent
        self.path = rom.with_suffix(".fidelity.json")
        self.results = []
        self.report = dict(cartridge=rom.name, sha256=sha256(rom.read_bytes()).hexdigest(),
                           status="running", frames=self.results)

    def write(self):
        self.path.write_text(json.dumps(self.report, indent=2)+"\n")

    def __enter__(self):
        self.path.with_suffix(".diff.png").unlink(missing_ok=True)
        self.write()
        return self

    def __exit__(self, kind, error, trace):
        self.report["status"] = "failed" if kind else "passed"
        if kind:
            self.report["error"] = str(error)
        self.write()
        print(f"{self.path.name}: {len(self.results)} frame comparisons, {self.report['status']}")

    def check(self, scene, tick, actual, reference, tolerance=0):
        if isinstance(reference, str):
            with Image.open(self.folder / reference) as source:
                expected = source.convert("RGB")
        else:
            expected = reference.convert("RGB")
        if expected.size != (240, 160) or actual.size != expected.size:
            raise ValueError(f"{scene} frame {tick}: expected full GBA viewport")
        expected = expected.point(lambda c: c & 248)
        delta = ImageChops.difference(actual, expected)
        r, g, b = delta.split()
        peak = ImageChops.lighter(ImageChops.lighter(r, g), b)
        count = 38400-peak.histogram()[0]
        largest = peak.getextrema()[1]
        row = dict(scene=scene, tick=tick, different_pixels=count, max_channel_delta=largest//8,
                   tolerance=tolerance)
        if isinstance(reference, str):
            row["reference"] = reference
        self.results.append(row)
        if largest > tolerance*8:
            box = peak.point(lambda c: 255 if c > tolerance*8 else 0).getbbox()
            strip = Image.new("RGB", (720, 160))
            strip.paste(expected)
            strip.paste(actual, (240, 0))
            strip.paste(delta.point(lambda c: min(255, c*8)), (480, 0))
            dest = self.path.with_suffix(".diff.png")
            strip.save(dest)
            row.update(bounds=box, diagnostic=dest.name)
            raise ValueError(f"{scene} frame {tick}: pixel mismatch in {box}; see {dest}")
        return count

    def verify_coverage(self):
        """Fail on forgotten new checkpoints or stale files from older runs."""
        manifest = (self.folder / "scene-assets.json").read_bytes()
        outputs = json.loads(manifest)["outputs"]
        captured = {name for name in outputs if name.endswith(".png")}
        compared = {row["reference"] for row in self.results if "reference" in row}
        self.report.update(manifest_sha256=sha256(manifest).hexdigest(),
                           source_images=len(captured), compared_images=len(compared))
        if not captured or captured != compared:
            raise ValueError(f"uncompared images: {sorted(captured-compared)}; "
                             f"stale references: {sorted(compared-captured)}")
        print(f"Both games: all {len(captured)} captured images checked")

    def replay(self, gba, route, advance, preview=()):
        images = []
        for tick, _, keys in route.steps():
            advance(keys, 1)
            if tick in route.samples:
                image = picture(gba)
                self.check(route.name, tick, image, f"{route.name}-ref-{tick}.png")
                if tick in preview:
                    images.append(image)
        return images
