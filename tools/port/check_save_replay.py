from ctypes import CDLL, c_uint8
from hashlib import sha256
import json
from pathlib import Path
from subprocess import PIPE, run
from sys import executable
from tempfile import TemporaryDirectory

from tools.emu.frontend import Emulator
from tools.port.check_save_boot import PARTITION, SAVE, check_save_boot
from tools.port.menu_probe import BUILD, MENU_CART, PROBE_CART
from tools.port.reset_contracts import ROOT, verified_images
from tools.port.routine_probe import Cartridge, ProbeError, comparison_report
from tools.port.scene_checks import Playback


TITLES = ("ebbr", "ebgsb")
KEYS = {"a": 1, "right": 16, "down": 128}
HOLD, PERIOD = 3, 60
PREFERENCE = 0x7f00


def occupied(game, image):
    stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
    offset = 0x4a if game == "ebbr" else 0x51
    data = bytearray(PARTITION)
    data[-2:] = image[0x2f0ba7:0x2f0ba9]
    for row in range(6):
        start = row*stride
        data[start:start+20] = image[0x2f0591:0x2f05a5]
        tag = 1 + row//2 + 3*TITLES.index(game)
        data[start+offset] = tag
        data[start+28] = tag
        data[start+30+(offset & 1)] = tag
    return bytes(data)


def actions():
    for slot in range(3):
        yield slot, None, ["down"]*slot + ["a", "right", "a", "down", "a"]
        source = (slot+1) % 3
        yield slot, source, ["down"]*source + ["a", "right", "a", "a"]


def match(where, expected, actual):
    if len(actual) != len(expected):
        raise ProbeError(f"{where}: expected {len(expected)} bytes, got {len(actual)}")
    if actual != expected:
        i = next(i for i, (a, b) in enumerate(zip(expected, actual)) if a != b)
        raise ProbeError(f"{where} SRAM +{i:#x}: expected {expected[i]:02x}, got {actual[i]:02x}")


def source_actions(game, image, initial):
    emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=False)
    pair = int.from_bytes(image[0x2f063e:0x2f0640], "little")*2
    blank = image[0x2f0591:0x2f05a5].ljust(pair//2, b"\0")*2
    try:
        emu.sram[:] = initial
        for tick in range(900):
            if hit := emu.step("start" if tick < 790 and tick % 30 < 4 else 0):
                raise ProbeError(f"{game} source menu stopped at {hit}")
        expected = bytearray(initial)
        expected[0x1ff0] = 0x31
        match(f"{game} source menu", expected, bytes(emu.sram))
        yield bytes(emu.sram)
        for slot, src, keys in actions():
            for key in keys:
                for frames, buttons in ((HOLD, key), (PERIOD-HOLD, 0)):
                    if hit := emu.run(frames, buttons):
                        raise ProbeError(f"{game} {key} stopped at {hit}")
            data = blank if src is None else expected[src*pair:(src+1)*pair]
            expected[slot*pair:(slot+1)*pair] = data
            actual = bytes(emu.sram)
            match(f"{game} source frame={emu.frame} slot={slot} from={src}", expected, actual)
            yield actual
    finally:
        emu.close()


def play(rom, images, retained, order):
    gba = CDLL(str(ROOT / "build/test.so"))
    if gba.gba_open(bytes(rom)):
        raise ProbeError("could not open standalone cartridge for save replay")
    advance = Playback(gba, None).advance
    expected = bytearray(retained)
    results = {}
    buffer = (c_uint8*32768)()
    if len(expected) != len(buffer):
        raise ProbeError("incomplete retained SRAM")
    for i, value in enumerate(expected):
        gba.gba_write8(SAVE+i, value)

    def compare(where):
        gba.gba_block(SAVE, len(buffer), buffer)
        match(where, expected, bytes(buffer))

    def press(key):
        advance(key, HOLD)
        advance(0, PERIOD-HOLD)

    advance(0, 520)
    compare("selector boot")
    for index, game in enumerate(order):
        results[game] = []
        choice = TITLES.index(game)
        if index:
            press(64)
        press(1)
        expected[PREFERENCE:PREFERENCE+32] = (b"MOTSEL128\x02\0\0"+choice.to_bytes(4, "little"))*2
        compare(f"{game} title")
        start = choice*PARTITION
        initial = bytes(expected[start:start+PARTITION])
        references = source_actions(game, images[game], initial)
        press(8)
        expected[start:start+PARTITION] = next(references)
        compare(f"{game} file menu")
        for (slot, src, keys), result in zip(actions(), references, strict=True):
            for key in keys:
                press(KEYS[key])
            expected[start:start+PARTITION] = result
            compare(f"{game} slot={slot} from={src} inputs={keys}")
            results[game].append([slot, src])
        press(2)
        compare(f"{game} selector return")
    return bytes(buffer), results


def replay(images):
    initial = b"".join(occupied(game, images[game]) for game in TITLES).ljust(32768, b"\xa5")
    with TemporaryDirectory(dir=MENU_CART.parent) as tmp:
        rom = Path(tmp) / "first.gba"
        rom.write_bytes(MENU_CART.read_bytes())
        retained, first = play(rom, images, initial, TITLES)
        restart = Path(tmp) / "restart.gba"
        restart.write_bytes(rom.read_bytes())
        child = run([executable, "-m", "tools.port.check_save_replay", "--restart", restart],
                    cwd=ROOT, input=retained, check=True, stdout=PIPE)
        second = json.loads(child.stdout)
        digest = sha256(retained).hexdigest()
        if second["input"] != digest or restart.read_bytes() != rom.read_bytes():
            raise ProbeError("restart cartridge or retained SRAM changed")
        return dict(cartridge=sha256(rom.read_bytes()).hexdigest(), retained=digest,
                    launches=[first, second["actions"]], hold=HOLD, period=PERIOD)


def check_saves(report, images):
    links = (Cartridge(MENU_CART, BUILD / "menu-cart.elf"),
             Cartridge(PROBE_CART, BUILD / "menu-probe.elf"))
    report.update(standalone=links[0].digest, probe=links[1].digest)
    for game, image in images.items():
        row = report["games"][game] = dict(patch_sha256=sha256(image).hexdigest())
        row.update(check_save_boot(game, image, links))
        print(f"{game}: {row['links'][links[0].digest]} reset cases per link, "
              f"{row['copies']} SNES copies and {row['fills']} fills")
    report["replay"] = replay(images)


if __name__ == "__main__":
    import sys

    images = dict(verified_images())
    if len(sys.argv) == 3 and sys.argv[1] == "--restart":
        retained = sys.stdin.buffer.read()
        _, results = play(Path(sys.argv[2]), images, retained, reversed(TITLES))
        print(json.dumps(dict(input=sha256(retained).hexdigest(), actions=results)))
    else:
        with comparison_report(BUILD / "save-check.json") as report:
            check_saves(report, images)
        print("mGBA: standalone erase and copy matched both patches across two fresh processes")
