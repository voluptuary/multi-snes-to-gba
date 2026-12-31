"""Sparse two-level lookup for the compiled HiROM block tables."""
from pathlib import Path
import re


def write_index():
    root = Path("build/collection")
    source = (root / "maps.c").read_text()
    with (root / "index.c").open("w") as out:
        print('#include "cpu.h"', file=out)
        for game in ("ebbr", "ebgsb"):
            table = source.split(f"const Block {game}[]={{", 1)[1].split("};", 1)[0]
            pages = {}
            for i, raw in enumerate(re.findall(r"\{(\d+),b", table), 1):
                pc = int(raw) & 0x3fffff
                page = pages.setdefault(pc >> 8, [0]*256)
                if page[pc & 255] or i > 65535:
                    raise ValueError("Duplicate or oversized dispatch table")
                page[pc & 255] = i
            if not pages:
                raise ValueError("Missing dispatch table")
            print(f"static const u16 {game}[][256]={{", file=out)
            for page in pages.values():
                print("{" + ",".join(map(str,page)) + "},", file=out)
            print("};",file=out)
            print(f"static const u16 *const {game}_pages[16384]={{",file=out)
            for i, number in enumerate(pages):
                print(f"[{number}]={game}[{i}],",file=out)
            print("};",file=out)
        print("const u16 *const *const lookup[]={ebbr_pages,ebgsb_pages};",file=out)
