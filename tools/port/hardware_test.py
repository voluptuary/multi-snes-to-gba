"""Stage the checked standalone link for a local flashcart, never the probe."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zlib import crc32

from tools.port.check_launcher_art import main as replay
from tools.port.contracts import ROOT
from tools.port.fidelity import Fidelity
from tools.port.menu_probe import MENU_CART
from tools.port.reset_contracts import verified_images


def stage(folder, name, rom, images, report):
    dest = folder / name
    digest = sha256(rom).hexdigest()
    # Keep emulator files away from any existing flashcart save. Publish
    # the actual file opened by mGBA only after the button-only route passes.
    with TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / dest.name
        staged.write_bytes(rom)
        run = Fidelity(staged, images.items(), resources=MENU_CART.parent)
        run.path = MENU_CART.parent / report
        with run:
            replay(run, images, staged)
            if staged.read_bytes() != rom:
                raise ValueError("staged cartridge changed during verification")
        staged.replace(dest)
    if dest.read_bytes() != rom:
        raise ValueError("hardware-test copy differs from checked image")
    dest.with_suffix(".sha256").write_text(f"{digest}  {dest.name}\n")
    print(f"{dest}: {len(rom)} bytes, SHA-256 {digest}")


def main():
    rom = MENU_CART.read_bytes()
    digest = sha256(rom).hexdigest()
    checks = json.loads(MENU_CART.with_suffix(".fidelity.json").read_text())
    if checks["status"] != "passed" or checks["sha256"] != digest:
        raise ValueError("standalone image has not passed collection-check")
    # ARM B from $08000000 to the CRT directly after the 192-byte header.
    # Check the boot logo independently of the input cache: a BIOS-skipping
    # emulator may accept bad bytes shared by the cache and packaged image.
    marker = rom.find(b"SRAM_V113")
    if (rom[:4] != bytes.fromhex("2e 00 00 ea") or crc32(rom[4:160]) != 0xd0beb55e
            or rom[178] != 0x96 or (sum(rom[160:190])+25) & 255
            or marker < 192 or marker % 4 or len(rom) & (len(rom)-1)):
        raise ValueError("invalid cartridge header, size or SRAM marker")

    folder = ROOT / "hardware-test"
    folder.mkdir(exist_ok=True)
    images = dict(verified_images())
    stage(folder, "TEBC-HT1.gba", rom, images, "hardware-test.fidelity.json")
    # Match the former cartridge capacity without changing the program,
    # header, save type or standalone BPS target. Never truncate a larger link.
    if len(rom) < 16 * 1024 * 1024:
        padded = rom.ljust(16 * 1024 * 1024, b"\xff")
        stage(folder, "HT1-16M.gba", padded, images, "hardware-test-16m.fidelity.json")


if __name__ == "__main__":
    main()
