"""Generate Thumb basic blocks and per-game dispatch maps from verified images."""
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from subprocess import run
from tools.port import gen
from .disasm import GAMES, trace, offset
from . import fallback

ROOT = Path("build/collection")
CC = ["arm-none-eabi-gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-Iport/core",
      "-ffreestanding", "-DPORT_GBA", "-Icollection", "-c"]


def jumps(_, i):
    if i.mode.startswith("rel"):
        sign = 1 << (8 * (i.size - 1) - 1)
        delta = (i.operand ^ sign) - sign
        dest = i.k << 16 | ((gen.snes(i) + i.size + delta) & 65535)
    else:
        dest = i.operand if i.mode == "absl" else i.k << 16 | i.operand
    return f"c->pc={dest};goto out;"


def blocks(t):
    heads = {i.target for i in t.insns.values() if i.target is not None}
    heads.update(t.script_entries)
    current = []
    for p, i in sorted(t.insns.items()):
        i.hirom_addr = i.k << 16 | (p & 65535)
        if current and (p in heads or gen.snes(current[-1])+current[-1].size != gen.snes(i)):
            yield current
            current = []
        current.append(i)
        if i.mnem in (*gen.STOP, *gen.CALL, *gen.COND, "SED", "MVN", "MVP") or len(current) == 40:
            yield current
            current = []
    if current:
        yield current


def translate(block):
    code = ["REGS LOAD"]
    for i in block:
        if i.mnem == "SED":
            code.append(f"unsupported(c,{gen.snes(i)});goto out;")
            break
        code.append(f"c->cyc+={gen.cycles(i)};" + gen.translate(i, jumps))
    last = block[-1]
    code.append(f"c->pc={gen.snes(last)+last.size};out: SAVE")
    return "\n".join(code)


def compile_file(path):
    obj = path.with_suffix(".o")
    inputs = [path, Path("port/core/gen.h"), Path("port/core/cpu.h"),
              Path("collection/dispatch.h"), Path(__file__)]
    if obj.exists() and all(item.stat().st_mtime_ns < obj.stat().st_mtime_ns for item in inputs):
        return
    temp = obj.with_suffix(".tmp")
    run([*CC, str(path), "-o", str(temp)], check=True)
    temp.replace(obj)


def generate():
    functions = {}
    maps = {}
    for game, source in GAMES.items():
        image = (ROOT / game / "rebuilt.sfc").read_bytes()
        if image != Path("build", source).read_bytes():
            raise ValueError("Rebuild mismatch")
        entries = []
        traced = trace(image)
        needs = gen.widths_needed(traced.insns)
        for block in blocks(traced):
            i = block[0]
            key = translate(block)
            index = functions.setdefault(key, sha256(key.encode()).hexdigest()[:20])
            # Use the spare high byte for the two M/X flags and their validity mask.
            encoded = gen.snes(i) | gen.flags(i)<<24 | needs[i.pc]<<26
            entries.append((i.pc, index, encoded))
        maps[game] = entries
    paths = []
    # Group by HiROM page so newly discovered routines do not renumber
    # thousands of unrelated functions or invalidate all object files.
    pages = defaultdict(list)
    emitted = set()
    for entries in maps.values():
        for p, index, _ in entries:
            if index not in emitted:
                pages[p>>12].append(index)
                emitted.add(index)
    bodies = {index: body for body,index in functions.items()}
    if len(bodies) != len(functions):
        raise ValueError("Duplicate block identifier")
    for page, indexes in sorted(pages.items()):
        path = ROOT / f"page{page:03x}.c"
        paths.append(path)
        text = '#include "gen.h"\nvoid unsupported(Cpu*,u32);\n'
        text += "".join(f"void b{n}(Cpu*c){{{bodies[n]}}}\n" for n in indexes)
        if not path.exists() or path.read_text()!=text:
            path.write_text(text)
    path = ROOT / "maps.c"
    paths.append(path)
    with path.open("w") as out:
        print('#include "dispatch.h"', file=out)
        for n in bodies:
            print(f"extern void b{n}(Cpu*);", file=out)
        for game, entries in maps.items():
            print(f"const Block {game}[]={{", file=out)
            for p, index, addr in entries:
                assert offset(addr & 0xffffff) == p
                print(f"{{{addr},b{index}}},", file=out)
            print("};", file=out)
        print("const Map games[]={", file=out)
        for game, entries in maps.items():
            print(f"{{{game},{len(entries)}}},", file=out)
        print("};", file=out)
    print(len(functions), "distinct blocks", flush=True)
    path = ROOT / "fallback.c"
    fallback.write(path)
    paths.append(path)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(compile_file, paths))
    (ROOT / "objects").write_text("\n".join(str(p.with_suffix(".o")) for p in paths))


if __name__ == "__main__":
    generate()
