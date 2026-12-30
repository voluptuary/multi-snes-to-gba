"""Prepare both SNES rebuilds from one unheadered EarthBound (USA) source."""
from os import environ
from pathlib import Path
from zipfile import ZipFile
from zlib import crc32

from collection.prepare import apply
from tools.port.contracts import ROOT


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
    patches = Path(environ.get("TEBC_PATCHES", build / "Patches070326.zip"))
    outputs = {}
    with ZipFile(patches) as archive:
        for name, expected in (("01 EBBR", 0x51bc901b), ("02 EBGSB", 0xf096a9ad)):
            patch = archive.read(name+".bps")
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
        for path, data in outputs.items():
            path.write_bytes(data)


if __name__ == "__main__":
    prepare()
