from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path
from subprocess import run

from collection.disasm import trace
from tools.port.check_field import check_direction, check_objects, check_surface
from tools.port.compile_field import BUILD, compile_field
from tools.port.native_leaf import Leaf, UnsupportedLeaf, lower
from tools.port.reset_contracts import ROOT, verified_images
from tools.port.routine_probe import ProbeError, Thumb, comparison_report, source_calls


def discover(image: bytes):
    graph = trace(image)
    callers = defaultdict(set)
    for ins in graph.insns.values():
        if ins.mnem in ("JSR", "JSL") and ins.target is not None:
            callers[ins.target].add((ins.mnem, ins.m, ins.x))
    accepted, blocked = {}, {}
    for start, contracts in sorted(callers.items()):
        address = start+0xc00000
        label = f"${address:06X}"
        if len(contracts) != 1 or any(m or x for _, m, x in contracts):
            blocked[label] = "ambiguous or non-16-bit caller"
            continue
        call, _, _ = next(iter(contracts))
        ret = "RTL" if call == "JSL" else "RTS"
        if ret == "RTS" and address >> 16 != 0xc0:
            blocked[label] = "local call outside probe bank"
            continue
        pc = start
        while pc in graph.insns and pc-start < 1024:
            ins = graph.insns[pc]
            pc += ins.size
            if ins.mnem in ("JSR", "JSL", "RTS", "RTL", "RTI"):
                break
        else:
            blocked[label] = "incomplete bounded routine"
            continue
        if ins.mnem != ret:
            blocked[label] = "nested call or different return"
            continue
        name = f"leaf_{address:06x}"
        leaf = Leaf(address, pc+0xc00000,
                    f"uint16_t {name}(uint16_t first, uint16_t second)",
                    {"a": "first", "x": "second"}, {}, {}, {}, ret)
        try:
            code = lower(image, leaf)
        except UnsupportedLeaf as error:
            blocked[label] = str(error)
            continue
        accepted[name] = (leaf, code)
    summary = dict(decoded_bytes=len(graph.owner), issues=sorted(graph.issues),
                   direct_targets=len(callers), excluded=blocked,
                   reasons=Counter(reason.split(": ")[-1] for reason in blocked.values()))
    return accepted, summary


def build_thumb(path: Path, code: str) -> Thumb:
    source = path.with_suffix(".c")
    source.write_text("#include <stdint.h>\n"+code)
    elf, binary = path.with_suffix(".elf"), path.with_suffix(".bin")
    run(["arm-none-eabi-gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-std=c11",
         "-Wall", "-Wextra", "-Werror", "-ffreestanding", "-nostdlib", "-fno-jump-tables",
         "-DEB_COMPILED_FIELD", "-Ibuild/native", "-Wl,-Ttext=0x08000000,-e,eb_walk_direction",
         "port/eb_intro.c", source, "-lgcc", "-o", elf], cwd=ROOT, check=True)
    run(["arm-none-eabi-objcopy", "-O", "binary", elf, binary], check=True)
    return Thumb(elf, binary.read_bytes())


def compare(game: str, machine: Thumb, leaf: Leaf) -> int:
    name = leaf.signature.split("(")[0].split()[-1]
    edges = (0, 1, 2, 3, 4, 5, 6, 7, 0x7f, 0x80, 0xff, 0x100,
             0x7ffe, 0x7fff, 0x8000, 0x8001, 0xff00, 0xfffe, 0xffff)
    with source_calls(game, leaf.start, leaf.ret) as (_, invoke):
        for a, x in product(edges, repeat=2):
            source = invoke(a, x)
            actual = machine.call(name, a, x)
            if source["m8"] or actual != source["a"]:
                raise ProbeError(f"{game} {name} A={a:#06x} X={x:#06x}: "
                                 f"expected {source['a']:#06x}, got {actual:#06x}")
    return len(edges)**2


def compile_and_compare(report) -> None:
    compile_field()
    for game, image in verified_images():
        accepted, summary = discover(image)
        summary["patch_sha256"] = sha256(image).hexdigest()
        report["games"][game] = summary
        required = {"leaf_c00434"}
        if game == "ebbr":
            required.add("leaf_f8e29c")
        if missing := required-accepted.keys():
            reasons = {name: summary["excluded"].get("$"+name[5:].upper(), "undiscovered")
                       for name in sorted(missing)}
            raise ProbeError(f"{game}: lost automatic coverage {reasons}")
        machine = build_thumb(BUILD / f"{game}-routines",
                              "".join(code for _, code in accepted.values()))
        summary["thumb_sha256"] = machine.digest
        cases = {name: compare(game, machine, leaf) for name, (leaf, _) in accepted.items()}
        directions = check_direction(game, (machine,))
        surfaces = check_surface(game, (machine,))
        hits, misses, doors = check_objects(game, image, (machine,))
        summary.update(automatic=cases, directions=directions, surfaces=surfaces,
                       objects=hits, misses=misses, doors=doors)
        print(f"{game}: {len(cases)} automatically selected leaves, {sum(cases.values())} "
              f"A/X pairs, {directions+surfaces+hits+misses} field checks, "
              f"{len(summary['excluded'])} direct targets outside automatic selection")


if __name__ == "__main__":
    with comparison_report(BUILD / "recompile.json") as results:
        compile_and_compare(results)
