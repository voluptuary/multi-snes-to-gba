"""Stage the checked standalone link for a local flashcart, never the probe."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.port.check_launcher_art import main as replay
from tools.port.contracts import ROOT
from tools.port.fidelity import Fidelity
from tools.port.launcher_art import selector_assets
from tools.port.menu_probe import MENU_CART
from tools.port.reset_contracts import verified_images


def main():
    rom = MENU_CART.read_bytes()
    digest = sha256(rom).hexdigest()
    checks = json.loads(MENU_CART.with_suffix(".fidelity.json").read_text())
    if checks["status"] != "passed" or checks["sha256"] != digest:
        raise ValueError("standalone image has not passed collection-check")
    # ARM B from $08000000 to the CRT directly after the 192-byte header.
    # Check the boot logo explicitly: a BIOS-skipping emulator may ignore it.
    marker = rom.find(b"SRAM_V113")
    if (rom[:4] != bytes.fromhex("2e 00 00 ea") or rom[4:160] != next(selector_assets())
            or rom[178] != 0x96 or (sum(rom[160:190])+25) & 255
            or marker < 192 or marker % 4 or len(rom) & (len(rom)-1)):
        raise ValueError("invalid cartridge header, size or SRAM marker")

    folder = ROOT / "hardware-test"
    folder.mkdir(exist_ok=True)
    dest = folder / "TEBC-HT1.gba"
    images = dict(verified_images())
    # Keep emulator files away from any existing flashcart save. Publish
    # the actual file opened by mGBA only after the button-only route passes.
    with TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / dest.name
        staged.write_bytes(rom)
        run = Fidelity(MENU_CART, images.items())
        run.path = MENU_CART.parent / "hardware-test.fidelity.json"
        run.report["cartridge"] = dest.name
        with run:
            replay(run, images, staged)
            if staged.read_bytes() != rom:
                raise ValueError("staged cartridge changed during verification")
        staged.replace(dest)
    if dest.read_bytes() != rom:
        raise ValueError("hardware-test copy differs from checked standalone image")
    dest.with_suffix(".sha256").write_text(f"{digest}  {dest.name}\n")
    print(f"{dest}: {len(rom)} bytes, SHA-256 {digest}")


if __name__ == "__main__":
    main()
