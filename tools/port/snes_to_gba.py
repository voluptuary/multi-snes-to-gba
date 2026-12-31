"""Compile an Asar program or decompile a patched HiROM, then build native code."""
import argparse
from collections import Counter, defaultdict
from fcntl import flock, LOCK_EX, LOCK_NB
from hashlib import sha256
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from zlib import crc32

from tools.disasm.hirom import HiROMEmitter
from tools.port.check_reset_prefix import check_prefix
from tools.port.check_transfers import check_transfers
from tools.port.contracts import ROOT
from tools.port.earthbound_profile import PROFILE, analyze
from tools.port.native_leaf import UnsupportedLeaf
from tools.port.native_reset import project_reset
from tools.port.native_transfer import discover_transfers
from tools.port.recompile import compare, discover, probe_cases
from tools.port.routine_probe import Cartridge, ProbeError, Thumb


ASAR = ROOT / "tools/bin/asar"


def assemble(assembly, reference, expected):
    """Use Asar for includes, macros, relocations and width suffixes.

    The reference is never the assembler's starting image: missing code or
    data in a decompilation must fail, not inherit the original bytes.
    """
    if assembly is None:
        if reference is None:
            raise ValueError("supply a patched .sfc or an Asar program")
        return reference.read_bytes()
    if reference is None and not expected:
        raise ValueError("assembly input needs a reference .sfc or its expected SHA-256")
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build") as tmp:
        output = Path(tmp) / "assembled.sfc"
        output.write_bytes(b"")
        run([str(ASAR), "--no-title-check", "--fix-checksum=off", assembly.name, output],
            cwd=assembly.parent, check=True)
        image = output.read_bytes()
    if reference is not None:
        original = reference.read_bytes()
        if image != original:
            i = next((i for i, (a, b) in enumerate(zip(original, image)) if a != b),
                     min(len(image), len(original)))
            raise ProbeError(f"{assembly} ${0xc00000+i:06X}: expected {original[i:i+4].hex()} "
                             f"({sha256(original).hexdigest()}), got {image[i:i+4].hex()} "
                             f"({sha256(image).hexdigest()})")
    return image


def plan(image, graph, required, *, transfers=None):
    # No speculative scans of unclassified data in a game build.
    routines, summary = discover(image, graph, include_heuristic=False)
    if transfers is None:
        transfers = discover_transfers(image, graph)
    if (not routines and not transfers) or len(routines)+len(summary["excluded"]) != summary["direct_targets"]:
        raise ProbeError("incomplete or empty direct target inventory")
    summary["routines"] = table = {}
    covered = set()
    for name, (leaf, code, slots) in routines.items():
        covered.update(range(leaf.start-0xc00000, leaf.end-0xc00000))
        # A change to a table or transitive callee invalidates a caller
        # even if that caller's instruction bytes are identical.
        unit = sha256(code.encode())
        for target in leaf.callees:
            unit.update(bytes.fromhex(table[f"leaf_{target:06x}"]["unit_sha256"]))
        table[name] = dict(entry=f"${leaf.start:06X}", end_exclusive=f"${leaf.end:06X}",
                           exits=[f"${pc:06X}" for pc in leaf.exits],
                           word_views=[f"$7E:{a:04X}" for a in sorted(leaf.word_views)],
                           caller_words=[f"D+${offset:02X}" for offset in leaf.dp_args],
                           return_kind=leaf.ret, entry_m=list(leaf.entry_m), m=16, x=16,
                           dbr="$7E", pbr=f"${leaf.start >> 16:02X}",
                           max_dp_bytes=leaf.frame_bytes, words=[f"$7E:{a:04X}" for a in slots],
                           source_sha256=sha256(image[leaf.start-0xc00000:leaf.end-0xc00000]).hexdigest(),
                           unit_sha256=unit.hexdigest(), callees=[f"${p:06X}" for p in leaf.callees])
    summary["transfers"] = bindings = {}
    for pc, row in transfers.items():
        key = f"${pc:06X}"
        reason = summary["excluded"].pop(key)
        summary["reasons"].subtract([reason.split(": ")[-1]])
        covered.update(range(pc-0xc00000, row.end-0xc00000))
        bindings[key] = dict(symbol=row.name, end_exclusive=f"${row.end:06X}",
                             kind="copy" if row.copy else "fill", m=8 if row.m8 else 16,
                             x=16, destination_dp=row.destination, source_dp=row.source,
                             unit_sha256=sha256(row.emit().encode()).hexdigest())
    summary["reasons"] = +summary["reasons"]
    summary["compiled_bytes"] = len(covered)
    # Rank missing targets by decoded call sites, not by the number of
    # callers that happened to reach them before another lowering error.
    # Count statically: these are not measured gameplay frequencies.
    calls = defaultdict(Counter)
    for ins in graph.insns.values():
        if ins.mnem in ("JSR", "JSL") and ins.target is not None:
            target = f"${0xc00000+ins.target:06X}"
            contract = f"{ins.mnem} M{8 if ins.m else 16}/X{8 if ins.x else 16}"
            calls[target][contract] += 1
    summary["blocked_calls"] = [
        dict(target=pc, sites=sum(calls[pc].values()), contracts=calls[pc], reason=why)
        for pc, why in sorted(summary["excluded"].items(), key=lambda row: (-sum(calls[row[0]].values()), row[0]))]
    summary["direct_sites"] = sum(sum(row.values()) for row in calls.values())
    for row in table.values():
        row["sites"] = sum(calls[row["entry"]].values())
    for key, binding in bindings.items():
        binding["sites"] = sum(calls[key].values())
    summary["sites_with_native_target"] = sum(row["sites"] for row in (*table.values(), *bindings.values()))
    summary["missing_required"] = {
        f"${p:06X}": summary["excluded"].get(f"${p:06X}", "not a discovered direct target")
        for p in required if f"leaf_{p:06x}" not in routines and p not in transfers}
    # A callable subgraph is not a native reset/NMI/IRQ implementation.
    summary["uncompiled_vectors"] = {
        name: f"${int.from_bytes(image[pos:pos+2], 'little'):06X}"
        for name, pos in (("reset", 0xfffc), ("nmi", 0xffea), ("irq", 0xffee))}
    return routines, summary


def compile_objects(folder, routines, transfers, reset=None):
    header = "#include <stdint.h>\n"
    if reset:
        (folder / "eb_reset_state.h").write_bytes((ROOT / "port/eb_reset_state.h").read_bytes())
        header += '#include "eb_reset_state.h"\n'
    (folder / "native.h").write_text(header + "".join(
        leaf.signature+";\n" for leaf, _, _ in routines.values()) +
        "".join(row.signature+";\n" for row in transfers.values()))
    (folder / "native.c").write_text('#include "native.h"\n' + (reset.emit() if reset else "") + "".join(
        code for _, code, _ in routines.values()) + "".join(row.emit() for row in transfers.values()))
    gcc = ["arm-none-eabi-gcc", "-mcpu=arm7tdmi", "-mthumb", "-Os", "-std=c11", "-ffreestanding",
           "-Wall", "-Wextra", "-Werror", "-fno-jump-tables", "-nostdlib"]
    run([*gcc, "-c", "native.c", "-o", "native.o"], cwd=folder, check=True)
    # A host-callable ELF, never padded or presented as a cartridge.
    entry = next(iter(routines)) if routines else next(iter(transfers.values())).name
    run([*gcc, "-Wl,-Ttext=0x08000000,-e,"+entry, "native.o", "-lgcc",
         "-o", "native.elf"], cwd=folder, check=True)
    run(["arm-none-eabi-objcopy", "-O", "binary", "native.elf", "native.bin"], cwd=folder, check=True)
    return Thumb(folder / "native.elf", (folder / "native.bin").read_bytes())


def collection_link(image, routines, transfers, reset, folder, report):
    """Explicit existing two-game development HAL. Never label another hack as either title."""
    from tools.port.compile_field import BUILD, party_header
    from tools.port.check_field import check_party
    from tools.port.check_launcher_art import main as replay
    from tools.port.fidelity import Fidelity
    from tools.port.launcher_art import launcher_header
    from tools.port.menu_probe import MENU_CART, link, scene_assets
    from tools.port.reset_contracts import verified_images

    images = dict(verified_images())
    selected = [name for name, data in images.items() if data == image]
    if len(selected) != 1:
        raise ProbeError("no collection HAL for this revision; native objects only")
    report["collection_inputs"] = {name: sha256(data).hexdigest() for name, data in images.items()}
    report["selected_module"] = selected[0]
    logo = launcher_header()
    scene_assets()
    module = party_header(image, routines)
    link(True, logo, party=module)
    machine = Cartridge(MENU_CART, BUILD / "menu-cart.elf")
    if not {"eb_random_draw", "eb_bounded_roll", "eb_stat_growth"} <= machine.symbols.keys():
        raise ProbeError("missing generated game bindings")
    report["output_sha256"] = machine.digest
    report["party_sha256"] = sha256(module.encode()).hexdigest()
    report["linked_party_cases"] = check_party(selected[0], image, (machine,))
    report["linked_transfers"] = check_transfers(selected[0], image, transfers, (machine,))
    report["linked_reset_projection"] = check_prefix(selected[0], folder / "rebuilt.sfc", reset, (machine,))
    # Use a disposable save directory, and publish only the image actually
    # booted and checked. Never carry a tester's SRAM into a compiler run.
    with TemporaryDirectory(dir=folder) as tmp:
        rom = Path(tmp) / "collection-dev.gba"
        rom.write_bytes(MENU_CART.read_bytes())
        checks = Fidelity(rom, images.items(), resources=BUILD)
        checks.path = folder / "collection-dev.fidelity.json"
        with checks:
            replay(checks, images, rom)
            if not checks.results or sha256(rom.read_bytes()).hexdigest() != machine.digest:
                raise ProbeError("empty replay or changed cartridge")
        report["linked_frame_comparisons"] = len(checks.results)
        rom.replace(folder / rom.name)


def build(reference=None, *, assembly=None, expected=None, required=(), collection=False,
          output_root=ROOT / "build/ports"):
    image = assemble(assembly, reference, expected)
    digest = sha256(image).hexdigest()
    folder = output_root / PROFILE / digest / ("collection-dev" if collection else "objects")
    folder.mkdir(parents=True, exist_ok=True)
    report = dict(profile=PROFILE, input_sha256=digest, input_bytes=len(image),
                  input_crc32=f"{crc32(image):08X}", status="running", release_verified=False,
                  assembly=str(assembly) if assembly else None, target=folder.name)
    manifest = folder / "report.json"
    result = folder / ("collection-dev.gba" if collection else "native.o")
    print(f"{PROFILE}: {manifest}", flush=True)
    # The collection backend has one shared build/native linker workspace.
    lock_path = output_root / ".collection.lock" if collection else folder / ".lock"
    with lock_path.open("a") as lock:
        flock(lock, LOCK_EX | LOCK_NB)
        result.unlink(missing_ok=True)
        manifest.write_text(json.dumps(report)+"\n")
        try:
            if expected is not None and digest != expected.lower():
                raise ProbeError(f"expected SHA-256 {expected}, got {digest}")
            with TemporaryDirectory(dir=folder) as tmp:
                stage = Path(tmp)
                graph = analyze(image)
                source = HiROMEmitter(image, graph).rebuild(stage, ASAR)
                report["rebuild_sha256"] = sha256(source.read_bytes()).hexdigest()
                transfers = discover_transfers(image, graph)
                routines, summary = plan(image, graph, required, transfers=transfers)
                report.update(summary)
                if summary["missing_required"]:
                    raise ProbeError(f"unsupported required routines: {summary['missing_required']}")
                try:
                    reset = project_reset(image, graph)
                except UnsupportedLeaf as exc:
                    if collection:
                        raise
                    reset = None
                    report["reset_projection"] = dict(status="blocked", reason=str(exc))
                machine = compile_objects(stage, routines, transfers, reset)
                report["thumb_sha256"] = machine.digest
                if reset:
                    report["reset_projection"] = check_prefix(digest, source, reset, (machine,))
                report["object_sha256"] = sha256((stage / "native.o").read_bytes()).hexdigest()
                report["differential_cases"] = cases = {}
                report["transfer_checks"] = check_transfers(digest, image, transfers, (machine,), rebuilt=source)
                for name, candidate in routines.items():
                    leaf, _, slots = candidate
                    cases[name] = compare(digest, machine, candidate, probe_cases(image, leaf, slots),
                                          rebuilt=source)
                if collection:
                    collection_link(image, routines, transfers, reset, stage, report)
                for file in sorted(stage.iterdir()):
                    if file.name != result.name:
                        file.replace(folder / file.name)
                (stage / result.name).replace(result)
            report["status"] = "passed"
        except Exception as exc:
            report.update(status="failed", error=str(exc))
            raise
        finally:
            manifest.write_text(json.dumps(report, indent=2)+"\n")
    transfer_cases = sum(row["cases"] for row in report["transfer_checks"].values())
    print(f"{result}: {len(routines)+len(transfers)}/{summary['direct_targets']} direct targets, "
          f"{len(summary['compiled_callers'])} callers, {sum(cases.values())+transfer_cases} SNES comparisons. "
          f"{len(summary['excluded'])} blocked; not a full game.")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, help="unheadered patched .sfc")
    parser.add_argument("--asm", type=Path, help="Asar entry file; requires --rom or --sha256")
    parser.add_argument("--sha256", help="require this exact assembled revision")
    parser.add_argument("--require", type=lambda s: int(s, 16), action="append", default=[],
                        help="require a translated hex SNES address (repeatable)")
    parser.add_argument("--collection-dev", action="store_true", help="link the existing two-game development HAL")
    args = parser.parse_args()
    build(args.rom, assembly=args.asm, expected=args.sha256, required=args.require, collection=args.collection_dev)
