"""Host-only input replays and frame-locked SNES ↔ GBA scene comparisons."""
from ctypes import c_uint16
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from os import environ
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageChops

from tools.port.event_trace import RECORD, capture_steps, event_observer

FRAME_CACHE = "scene-frames.zip"


@dataclass(frozen=True)
class Route:
    """Relative to a known scene entry. Tick zero is the first input frame."""
    game: str
    name: str
    segments: tuple  # (frame count, SNES button string), empty string = idle
    samples: tuple
    events: bool = False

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
        if folder.name != self.game:
            raise ValueError(f"{self.name}: wrong source title {folder.name}")
        steps = capture_steps(self, emu, folder) if self.events else self.steps()
        for tick, buttons, _ in steps:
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
    def __init__(self, rom, sources, *, resources=None):
        self.folder = resources if resources is not None else rom.parent
        self.path = rom.with_suffix(".fidelity.json")
        self.results = []
        self.report = dict(cartridge=rom.name, sha256=sha256(rom.read_bytes()).hexdigest(),
                           status="running", frames=self.results)
        self.game = "launcher"
        self.sources = {game: sha256(image).hexdigest() for game, image in sources}
        self.manifest = (self.folder / "scene-assets.json").read_bytes()
        assets = json.loads(self.manifest)
        if (set(self.sources) != {"ebbr", "ebgsb"} or len(set(self.sources.values())) != 2
                or any(assets["inputs"][g] != h for g, h in self.sources.items())):
            raise ValueError("scene references do not match the two verified patches")
        self.outputs = assets["outputs"]
        self.frames = None
        self.previews = environ.get("FIDELITY_PREVIEWS") == "1"
        self.report.update(manifest_sha256=sha256(self.manifest).hexdigest(),
                           patch_sha256=self.sources, routes=[])

    def select(self, game):
        if game not in self.sources:
            raise ValueError(f"unknown title {game}")
        self.game = game

    def reference(self, name):
        key = f"{self.game}/{name}"
        if self.game == "launcher" or Path(name).name != name or key not in self.outputs:
            raise ValueError(f"no {self.game} source reference for {name}")
        expected = self.outputs[key]
        if name.endswith(".png"):
            # The manifest assigns each checkpoint to a title even when
            # multiple checkpoints share identical compressed pixels.
            if self.frames is not None:
                data = self.frames.read(expected)
            else:
                with ZipFile(self.folder / FRAME_CACHE) as frames:
                    data = frames.read(expected)
        else:
            data = (self.folder / key).read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError(f"changed source reference: {key}")
        return data

    def preview(self, name, image):
        if self.previews:
            image.save(self.folder / name)

    def write(self):
        self.path.write_text(json.dumps(self.report, indent=2)+"\n")

    def __enter__(self):
        self.path.with_suffix(".diff.png").unlink(missing_ok=True)
        self.write()
        try:
            self.frames = ZipFile(self.folder / FRAME_CACHE)
        except Exception as error:
            self.report.update(status="failed", error=str(error))
            self.write()
            raise
        return self

    def __exit__(self, kind, error, trace):
        self.frames.close()
        self.frames = None
        self.report["status"] = "failed" if kind else "passed"
        if kind:
            self.report["error"] = str(error)
        self.report["coverage"] = {}
        for game in ("launcher", *self.sources):
            rows = [r for r in self.results if r["game"] == game]
            self.report["coverage"][game] = dict(
                comparisons=len(rows), scenes=sorted({r["scene"] for r in rows}),
                compared_images=len({r["reference"] for r in rows if "reference" in r}),
                source_images=sum(k.startswith(game+"/") and k.endswith(".png") for k in self.outputs))
        self.write()
        print(f"{self.path.name}: {len(self.results)} frame comparisons, {self.report['status']}")

    def check(self, scene, tick, actual, reference, *, live_source="launcher"):
        # Additive EBBR roll rounding is not a global or cross-title allowance.
        tolerance = int((self.game, scene) == ("ebbr", "ebbr-roll"))
        if isinstance(reference, str):
            with Image.open(BytesIO(self.reference(reference))) as source:
                expected = source.convert("RGB")
        else:
            if live_source != self.game:
                raise ValueError(f"{live_source} live reference cannot validate {self.game}")
            expected = reference.convert("RGB")
        if expected.size != (240, 160) or actual.size != expected.size:
            raise ValueError(f"{scene} frame {tick}: expected full GBA viewport")
        expected = expected.point(lambda c: c & 248)
        delta = ImageChops.difference(actual, expected)
        r, g, b = delta.split()
        peak = ImageChops.lighter(ImageChops.lighter(r, g), b)
        count = 38400-peak.histogram()[0]
        largest = peak.getextrema()[1]
        row = dict(game=self.game, scene=scene, tick=tick, different_pixels=count, max_channel_delta=largest//8,
                   tolerance=tolerance)
        if isinstance(reference, str):
            row["reference"] = reference
        self.results.append(row)
        if largest > tolerance*8:
            mismatches = peak.point(lambda c: 255 if c > tolerance*8 else 0)
            box = mismatches.getbbox()
            y = box[1]
            x = mismatches.crop((0, y, 240, y+1)).getbbox()[0]
            row["first_difference"] = dict(x=x, y=y, expected=expected.getpixel((x, y)),
                                           actual=actual.getpixel((x, y)))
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
        captured = {name for name in self.outputs if name.endswith(".png")}
        if any(Path(name).parent.as_posix() not in self.sources for name in captured):
            raise ValueError("unassigned source image")
        for game in self.sources:
            expected = {Path(name).name for name in captured if name.startswith(game+"/")}
            compared = {row["reference"] for row in self.results
                        if row["game"] == game and "reference" in row}
            if not expected or expected != compared:
                raise ValueError(f"{game}: uncompared images: {sorted(expected-compared)}; "
                                 f"stale references: {sorted(compared-expected)}")
            print(f"{game}: all {len(expected)} captured images checked")
        traces = {key for key in self.outputs if key.endswith("-events.bin")}
        for row in self.report.get("event_checks", ()):
            key = f"{row['game']}/{row['scene']}-events.bin"
            if key not in traces:
                raise ValueError(f"unexpected or repeated event trace: {key}")
            traces.remove(key)
            if not row["fields"] or (self.folder / key).stat().st_size != row["fields"]*RECORD.size:
                raise ValueError(f"incomplete event trace: {key}")
        if traces:
            raise ValueError(f"uncompared event traces: {sorted(traces)}")
        if "event_checks" in self.report:
            count = sum(row["fields"] for row in self.report["event_checks"])
            print(f"mGBA: event queue, door latch and title-specific flags matched {count} fields")

    def replay(self, gba, route, advance, preview=()):
        if route.game != self.game:
            raise ValueError(f"{route.game} route {route.name} cannot run on {self.game}")
        self.report["routes"].append(dict(game=route.game, name=route.name, segments=route.segments))
        observe = None
        if route.events:
            link = "menu-probe" if self.report["cartridge"] == "menu-probe.gba" else "menu-cart"
            observe = event_observer(gba, self, route, self.folder / (link+".elf"))
        images = []
        for tick, _, keys in route.steps():
            advance(keys, 1)
            if observe:
                observe(tick, keys)
            if tick in route.samples:
                image = picture(gba)
                self.check(route.name, tick, image, f"{route.name}-ref-{tick}.png")
                if tick in preview:
                    images.append(image)
        return images
