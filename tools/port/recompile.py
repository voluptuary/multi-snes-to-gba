from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from itertools import product
from pathlib import Path
from struct import pack, unpack
from subprocess import run

from collection.disasm import trace
from tools.port.check_destinations import check_destinations
from tools.port.check_field import (check_direction, check_doors, check_filter, check_objects,
                                    check_queue, check_reset, check_surface)
from tools.port.compile_field import BUILD, compile_field
from tools.port.compile_queue import door_routines, lower_contacts, lower_queue, queue_leaves
from tools.port.native_leaf import Leaf, UnsupportedLeaf, decode, lower
from tools.port.reset_contracts import ROOT, verified_images
from tools.port.routine_probe import RAM, ProbeError, Thumb, comparison_report, source_calls


def bind_probe(image: bytes, leaf: Leaf):
    cells = set()
    for pc, op, mode, address in decode(image, leaf):
        if mode != "abs" or op == "JMP":
            continue
        if address < 0x2000 or address == 0xffff or {address-1, address+1} & cells:
            raise UnsupportedLeaf(f"${pc:06X}: overlapping or reserved scalar")
        cells.add(address)
    slots = tuple(sorted(cells))
    reads = {address: f"out[{index}]" for index, address in enumerate(slots, 3)}
    return replace(leaf, reads=reads, writes={key: dest+" = {value};" for key, dest in reads.items()}), slots


def probe_leaf(start: int, end: int, ret: str, *, frameless=False) -> Leaf:
    name = f"leaf_{start:06x}"
    return Leaf(start, end,
                f"uint16_t {name}(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)",
                {"a": "first", "x": "second", "y": "third"},
                {}, {}, {}, ret, probe=True, frameless=frameless)


def isolated_frames(image: bytes, owner):
    """Heuristic only: raw JSR patterns are not evidence of a live caller.

    Restrict unknown regions to private words and register operations,
    with no absolute addresses or hardware access, even in the host probe.
    """
    prefix = bytes.fromhex("c2 31 0b 48 7b 69")
    pos = image.find(prefix)
    while pos >= 0:
        start = pos
        pos = image.find(prefix, start+1)
        if start in owner:
            continue
        end = image.find(b"\x2b\x60", start+10, start+256)
        if (end < 0 or any(i in owner for i in range(start, end+2))
                or (start % 65536 < 0x8170 and (end+1) % 65536 >= 0x8141)):
            continue
        bank = start & ~65535
        call = b"\x20"+pack("<H", start & 65535)
        if image.count(call, bank, bank+65536) < 2:
            continue
        leaf = probe_leaf(start+0xc00000, end+2+0xc00000, "RTS")
        try:
            if any(mode not in ("dp", "immm", "immx", "imp", "rel8")
                   for _, _, mode, _ in decode(image, leaf)):
                continue
            code = lower(image, leaf)
        except UnsupportedLeaf:
            continue
        yield leaf, code, ()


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
        bank = (start & ~65535) if ret == "RTS" else 0
        if start < bank+0x8170 and pc > bank+0x8141:
            blocked[label] = "routine overlaps host probe"
            continue
        try:
            frameless = image[start:start+3] != b"\xc2\x31\x0b"
            candidate = probe_leaf(address, pc+0xc00000, ret, frameless=frameless)
            leaf, slots = bind_probe(image, candidate)
            code = lower(image, leaf)
        except UnsupportedLeaf as error:
            blocked[label] = str(error)
            continue
        accepted[f"leaf_{address:06x}"] = (leaf, code, slots)
    isolated = {}
    for leaf, code, slots in isolated_frames(image, graph.owner):
        if f"${leaf.start:06X}" not in blocked:
            isolated[f"leaf_{leaf.start:06x}"] = (leaf, code, slots)
    summary = dict(decoded_bytes=len(graph.owner), issues=sorted(graph.issues),
                   frameless=[name for name, (leaf, _, _) in accepted.items() if leaf.frameless],
                   direct_targets=len(callers), excluded=blocked, isolated_candidates=sorted(isolated),
                   reasons=Counter(reason.split(": ")[-1] for reason in blocked.values()))
    return accepted | isolated, summary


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


EDGES = (0, 1, 2, 3, 4, 5, 6, 7, 0x7f, 0x80, 0xff, 0x100,
         0x7ffe, 0x7fff, 0x8000, 0x8001, 0xff00, 0xfffe, 0xffff)


def input_pairs(image: bytes, leaf: Leaf) -> list[tuple[int, int]]:
    code = decode(image, leaf)
    values = set(EDGES)
    for _, op, mode, value in code:
        if op in ("CMP", "CPX") and mode in ("immm", "immx"):
            values.update(((value-1) & 65535, value, (value+1) & 65535))
    cases = set(product(values, repeat=2))
    if ([op for _, op, _, _ in code[:4]] == ["CMP", "BCS", "CPX", "BCS"]
            and code[0][2] == "immm" and code[2][2] == "immx"):
        width, height = code[0][3], code[2][3]
        if (width+1)*(height+1) <= 65536:
            cases.update(product(range(width+1), range(height+1)))
    return sorted(cases)


def probe_cases(image, leaf, slots):
    """Exercise compare boundaries independently of scalar inputs.

    In particular a Cartesian A/X sweep with scalar values advancing
    once per pair can otherwise pin each X to just one memory state.
    """
    pairs = input_pairs(image, leaf)
    values = set(EDGES)
    for _, op, mode, value in decode(image, leaf):
        if op in ("CMP", "CPX", "CPY", "LDA") and mode in ("immm", "immx"):
            values.update(((value-1) & 65535, value, (value+1) & 65535))
    for index, (a, x) in enumerate(pairs):
        yield a, x, (a*257+x*73) & 65535, tuple(EDGES[(index+i) % len(EDGES)]
                                               for i in range(len(slots)))
    for i in range(len(slots)):
        for a, word in product(sorted(values), repeat=2):
            inputs = [0] * len(slots)
            inputs[i] = word
            yield a, 0, 0, tuple(inputs)


def native_result(machine, name, a, x, y, words, d, flags):
    if not 0x100 <= d < 0x1ff0:
        raise ProbeError(f"{name}: unsupported caller D=${d:04X}")
    frame = pack(f"<{len(words)+3}H", d, 0xbeef, flags & 0xc3, *words)
    guard = b"\x5a\xa5"*4
    machine.cpu.mem_write(RAM, guard+frame+guard)
    result = machine.call(name, a, x, y, RAM+len(guard))
    raw = machine.cpu.mem_read(RAM, len(frame)+2*len(guard))
    if not raw.startswith(guard) or not raw.endswith(guard):
        raise ProbeError(f"{name}: out-of-frame store at {(a, x, y, words)}")
    return result, *unpack(f"<{len(words)+3}H", raw[len(guard):-len(guard)])


def compare(game: str, machine: Thumb, candidate, cases) -> int:
    leaf, _, slots = candidate
    name = f"leaf_{leaf.start:06x}"
    with source_calls(game, leaf.start, leaf.ret, set_flags=leaf.frameless) as (ram, invoke):
        count = 0
        for a, x, y, inputs in cases:
            for offset, value in zip(slots, inputs):
                ram[offset:offset+2] = pack("<H", value)
            flags = ((count & 3) | ((count & 12) << 4)) if leaf.frameless else 0
            source = invoke(a, x, y, flags)
            expected = (source["a"], source["x"], source["y"], source["p"] & 0xc3,
                        *(int.from_bytes(ram[p:p+2], "little") for p in slots))
            actual = native_result(machine, name, a, x, y, inputs, source["d"], flags)
            if source["m8"] or actual != expected:
                raise ProbeError(f"{game} {name} A={a:#06x} X={x:#06x} Y={y:#06x} "
                                 f"flags={flags:#04x} words={inputs}: expected {expected}, got {actual}")
            count += 1
        if count < (16 if leaf.frameless else 1):
            raise ProbeError(f"{game} {name}: incomplete input coverage")
    return count


def audit_binding(image, leaves, translate):
    """A strict record rule must consume every source bit it claims.

    This applies to complete templates only, not routines with intentionally
    dead fields. Mutations are host-only, never run or published.
    """
    copy = bytearray(image)
    rejected = changed = 0
    for leaf in leaves:
        original = translate(image, leaf)
        for pc in range(leaf.start, leaf.end):
            for bit in range(8):
                copy[pc-0xc00000] ^= 1 << bit
                try:
                    if translate(copy, leaf) == original:
                        raise ProbeError(f"${pc:06X} bit {bit}: unconsumed source bit")
                    changed += 1
                except UnsupportedLeaf:
                    rejected += 1
                finally:
                    copy[pc-0xc00000] ^= 1 << bit
    return dict(rejected=rejected, changed=changed)


def compile_and_compare(report) -> None:
    compile_field()
    for game, image in verified_images():
        accepted, summary = discover(image)
        summary["patch_sha256"] = sha256(image).hexdigest()
        report["games"][game] = summary
        summary["queue_binding_bits"] = audit_binding(image, queue_leaves(), lower_queue)
        summary["contact_binding_bits"] = audit_binding(image, door_routines()[:1], lower_contacts)
        required = {"leaf_c00434", "leaf_c00aa1", "leaf_c0263d", "leaf_c079ec",
                    "leaf_c2effd", "leaf_c2f04e", "leaf_c4fb42", "leaf_efe6e2",
                    "leaf_c47866", "leaf_c14012", "leaf_c14049",
                    "leaf_c064d4", "leaf_c0705f", "leaf_c10036", "leaf_c1007e",
                    "leaf_c1ac9b", "leaf_c2fad2", "leaf_c2fad8", "leaf_c44e44",
                    "leaf_c49ca8", "leaf_c4fd45", "leaf_efe6cf", "leaf_efe746",
                    "leaf_efe759", "leaf_efea9e"}
        if game == "ebbr":
            required.update(("leaf_f8e29c", "leaf_c4b587", "leaf_c4b595"))
        if missing := required-accepted.keys():
            reasons = {name: summary["excluded"].get("$"+name[5:].upper(), "undiscovered")
                       for name in sorted(missing)}
            raise ProbeError(f"{game}: lost automatic coverage {reasons}")
        machine = build_thumb(BUILD / f"{game}-routines",
                              "".join(code for _, code, _ in accepted.values()))
        summary["thumb_sha256"] = machine.digest
        summary["scalar_words"] = {name: [f"$7E:{w:04X}" for w in slots]
                                   for name, (_, _, slots) in accepted.items() if slots}
        summary["results_order"] = ["A", "X", "Y", "P & $C3", "scalar words in address order"]
        summary["automatic"] = cases = {}
        for name, candidate in accepted.items():
            leaf, _, slots = candidate
            cases[name] = compare(game, machine, candidate, probe_cases(image, leaf, slots))
        directions = check_direction(game, (machine,))
        surfaces = check_surface(game, (machine,))
        hits, misses, doors = check_objects(game, image, (machine,))
        resets = check_reset(game, (machine,))
        queue = check_queue(game, image, (machine,))
        interactions = check_doors(game, image, (machine,))
        destinations, gates = check_destinations(game, image, (machine,))
        filters = check_filter(game, (machine,))
        summary.update(directions=directions, surfaces=surfaces, objects=hits, misses=misses,
                       doors=doors, resets=resets, queue=queue, interactions=interactions, filters=filters,
                       destinations=destinations, gate_cases=gates)
        total = directions+surfaces+hits+misses+resets+queue+interactions+filters+destinations+gates
        print(f"{game}: {len(cases)} automatically selected leaves, {sum(cases.values())} "
              f"register/memory cases, {total} field checks, "
              f"{len(summary['excluded'])} direct targets outside automatic selection")


if __name__ == "__main__":
    with comparison_report(BUILD / "recompile.json") as results:
        compile_and_compare(results)
