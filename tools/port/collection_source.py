"""Prepare both SNES rebuilds from one unheadered EarthBound (USA) source."""
from os import environ
from contextlib import nullcontext
from pathlib import Path
from zipfile import ZipFile
from zlib import crc32

from tools.disasm.hirom import HiROMEmitter
from tools.port.bps import apply
from tools.port.contracts import ROOT
from tools.port.earthbound_profile import analyze


PATCHES = (("ebbr", "01 EBBR", 0x51bc901b), ("ebgsb", "02 EBGSB", 0xf096a9ad))


def patch_source():
    """A partial loose pair must fail, never mix revisions with a fallback ZIP."""
    if "TEBC_PATCHES" in environ:
        return Path(environ["TEBC_PATCHES"])
    build = ROOT / "build"
    if any((build / "inputs" / (name+".bps")).exists() for _, name, _ in PATCHES):
        return build / "inputs"
    return build / "Patches070326.zip"


def clean_source(*, required=True):
    source_path = Path(environ.get("EARTHBOUND", ROOT / "build/inputs/EarthBound (USA).sfc"))
    if not required and "EARTHBOUND" not in environ and not source_path.is_file():
        return None
    source = source_path.read_bytes()
    if len(source) != 3145728 or crc32(source) != 0xdc9bb451:
        raise ValueError("expected clean, unheadered EarthBound (USA), CRC32 DC9BB451")
    return source


def prepare():
    build = ROOT / "build"
    source = clean_source(required=False)
    if source is None:
        print("Using previously prepared US patch outputs; set EARTHBOUND to rebuild from source.")
    patches = patch_source()
    outputs = {}
    with (nullcontext() if patches.is_dir() else ZipFile(patches)) as archive:
        for _, name, expected in PATCHES:
            patch = archive.read(name+".bps") if archive else (patches / (name+".bps")).read_bytes()
            if (patch[:4] != b"BPS1" or crc32(patch[:-4]) != int.from_bytes(patch[-4:], "little")
                    or int.from_bytes(patch[-12:-8], "little") != 0xdc9bb451
                    or int.from_bytes(patch[-8:-4], "little") != expected):
                raise ValueError(f"{name}: wrong US source or patch revision")
            path = build / (name+".sfc")
            data = apply(source, patch) if source is not None else path.read_bytes()
            if len(data) != 0x400000 or crc32(data) != expected:
                raise ValueError(f"{name}: wrong patched image")
            outputs[path] = data
    if source is not None:
        build.mkdir(exist_ok=True)
        for path, data in outputs.items():
            path.write_bytes(data)


def rebuild(asar):
    for game, name, _ in PATCHES:
        image = (ROOT / "build" / (name+".sfc")).read_bytes()
        folder = ROOT / "build/collection" / game
        folder.mkdir(parents=True, exist_ok=True)
        graph = analyze(image)
        (folder / "issues.txt").write_text("\n".join(sorted(graph.issues)))
        HiROMEmitter(image, graph).rebuild(folder, asar, banked=True)
        print(f"{game}: {len(graph.insns)} instructions, {len(graph.owner)} decoded bytes, "
              f"{len(graph.issues)} issues, verified byte-for-byte")


if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--asar", type=Path, help="also emit and verify both banked Asar projects")
    args = parser.parse_args()
    prepare()
    if args.asar:
        rebuild(args.asar)
