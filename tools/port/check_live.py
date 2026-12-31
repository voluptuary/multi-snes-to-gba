"""Drive native probes from real patched calls, without reset-shim inputs."""
from collections import Counter
from hashlib import sha256
import json
from struct import unpack_from

from tools.emu.frontend import MAXWATCH
from tools.port.beginnings_art import AFTER_ROLL, BEDROOM, LAMP, SWIRL
from tools.port.check_field import (QUEUE_GUARD, door_result, door_snapshot, filter_result,
                                    queue_snapshot)
from tools.port.compile_field import BUILD, field_leaves
from tools.port.compile_queue import queue_leaves
from tools.port.lamp_battle import BATTLE, TARGET
from tools.port.menu_art import captures, suggestions
from tools.port.menu_probe import MENU_CART, PROBE_CART
from tools.port.onett_art import DOORS, REEXIT, ROOM_SAMPLES
from tools.port.recompile import discover, native_result
from tools.port.reset_contracts import verified_images
from tools.port.routine_probe import RAM, Cartridge, ProbeError, Thumb, comparison_report
from tools.port.walk_paths import check_paths


# Per-title baselines are intentionally different. Counts include repeated
# calls in one field; a silently shortened route must not pass.
REQUIRED = {
    "ebbr": {0xc06aca: 1, 0xc064e3: 2, 0xc0404f: 287, 0xc054c9: 1088, 0xc14012: 12,
             0xc14049: 11, 0xc0263d: 120, 0xc4fb42: 7, 0xc2effd: 3, 0xc2f04e: 1,
             0xc064d4: 1, 0xc10036: 1, 0xc1007e: 3, 0xc1ac9b: 3, 0xc44e44: 21,
             0xc49ca8: 17, 0xc4fd45: 1, 0xc08e9a: 264, 0xc0914b: 167,
             0xc0915b: 871, 0xc09231: 663, 0xc45f7b: 158, 0xc08ff7: 4383,
             0xc09032: 1585, 0xf8f0bd: 286, 0xc1dd4d: 3, 0xc1003c: 1, 0xef0262: 1,
             0xc1d08b: 164, 0xc088a5: 481, 0xc0879d: 64, 0xc43caa: 55, 0xc3e4ca: 37,
             0xc0ae34: 25, 0xc3e4d4: 13, 0xc0886c: 4, 0xc0887a: 2},
    "ebgsb": {0xc06aca: 3, 0xc06b3d: 6, 0xc064e3: 6, 0xc06537: 1, 0xc0654e: 1,
              0xc0404f: 1060, 0xc054c9: 410, 0xc14012: 15, 0xc14049: 15,
              0xc00434: 1920, 0xc4fb42: 4, 0xc00aa1: 6,
               0xc064d4: 1, 0xc44e44: 18, 0xc49ca8: 3, 0xc4fd45: 1,
               0xc08e9a: 124, 0xc0914b: 4990, 0xc0915b: 8324, 0xc09231: 4886, 0xc45f7b: 93,
               0xc08ff7: 1979, 0xc09032: 7192, 0xc1d08b: 80, 0xc0879d: 109,
               0xc3e4ca: 20, 0xc0ae34: 12, 0xc43caa: 8, 0xc0886c: 7, 0xc3e4d4: 3, 0xc0887a: 3},
}
ANCHORS = {"ebbr": (0xc49e58, 4309), "ebgsb": (0xc1ff2a, 389)}
NESTED = {0xc06aca: {0xc064e3}, 0xc06b3d: {0xc064e3, 0xc06537, 0xc0654e}}


def word(ram, addr):
    return unpack_from("<H", ram, addr)[0]


def caller_site(image, ram, pc, stack, ret):
    """Verify the stacked return and the complete supported call path."""
    long = ret == "RTL"
    if ret not in ("RTS", "RTL") or not 0 <= stack <= 0x1fff-(3 if long else 2):
        raise ProbeError(f"${pc:06X}: invalid {ret} caller stack ${stack:04X}")
    bank = ram[stack+3] if long else pc >> 16
    # Both instructions push the address of the final operand byte.
    offset = word(ram, stack+1) - (3 if long else 2)
    # HiROM $80:9951 mirrors $C0:9951. This JSL dispatches through
    # JMP [$0A5A]; the straight-line handler tail-jumps without a new push.
    if long and (bank, offset, pc) == (0x80, 0x9951, 0xc0887a):
        if (image[0x9951:0x9955] != bytes.fromhex("22 9e 9d c0")
                or image[0x9d9e:0x9da1] != bytes.fromhex("dc 5a 0a")
                or bytes(ram[0xa5a:0xa5d]) != bytes.fromhex("bb 9f c0")
                or image[0x9fbb:0x9fc8] != bytes.fromhex("b7 80 c8 c8 84 94 eb aa eb 5c 7a 88 c0")):
            raise ProbeError("$809951: unverified dispatch to $C0887A")
        return "$809951"
    if bank < 0xc0 or offset < 0:
        raise ProbeError(f"${pc:06X}: unsupported caller ${bank:02X}:{offset:04X}")
    addr = (bank << 16) | offset
    index = addr - 0xc00000
    target = pc.to_bytes(3, "little")
    expected = b"\x22"+target if long else b"\x20"+target[:2]
    actual = image[index:index+len(expected)]
    if actual != expected:
        raise ProbeError(f"${addr:06X} -> ${pc:06X}: expected {expected.hex()}, got {actual.hex()}")
    return f"${addr:06X}"


def linked_result(cart, pc, r, ram):
    if pc == 0xc06aca:
        return door_result(cart, r["a"], door_snapshot(ram)).hex(),
    if pc == 0xc06b3d:
        return filter_result(cart, queue_snapshot(ram)).hex(),
    if pc == 0xc0404f:
        if r["a"] != 0:
            raise ProbeError("unsupported nonzero field control style")
        pad = word(ram, 0x65)
        keys = ((pad & 0x300) >> 4) | ((pad & 0x800) >> 5) | ((pad & 0x400) >> 3)
        return cart.call("eb_field_direction", keys, word(ram, 0x5d9a)),
    if pc == 0xc054c9:
        cart.cpu.mem_write(RAM, bytes(ram[0xe000:0xf000])+bytes(ram[0x5da8:0x5dac]))
        result = cart.call("eb_field_surface", RAM, r["a"], r["x"], RAM+4096)
        return result, cart.cpu.mem_read(RAM+4096, 4).hex()
    head = RAM+len(QUEUE_GUARD)
    initial = queue_snapshot(ram)
    cart.cpu.mem_write(RAM, initial)
    if pc == 0xc064d4:
        cart.call("eb_queue_reset", head)
        result = None
    elif pc == 0xc064e3:
        script = unpack_from("<I", ram, r["d"]+14)[0]
        cart.call("eb_queue_event", head, r["a"], script)
        result = None
    elif pc in (0xc06537, 0xc0654e):
        result = cart.call("eb_queue_head_kind" if pc == 0xc06537 else "eb_queue_head_script", head)
    else:
        raise ProbeError(f"missing native projection for ${pc:06X}")
    return result, cart.cpu.mem_read(RAM, len(initial)).hex()


def source_result(pc, r, ram, slots):
    if pc == 0xc06aca:
        return door_snapshot(ram).hex(),
    if pc == 0xc06b3d:
        return queue_snapshot(ram).hex(),
    if pc == 0xc0404f:
        return r["a"],
    if pc == 0xc054c9:
        return r["a"], bytes(ram[0x5da8:0x5dac]).hex()
    if pc in (0xc064d4, 0xc064e3, 0xc06537, 0xc0654e):
        result = None
        if pc == 0xc06537:
            result = r["a"]
        elif pc == 0xc0654e:
            result = unpack_from("<I", ram, r["d"]+6)[0]
        return result, queue_snapshot(ram).hex()
    return r["a"], r["x"], r["y"], r["p"] & 0xc3, *(word(ram, p) for p in slots)


def growth_result(cart, image, r, ram):
    """Project a real caller onto the smaller cartridge ABI, not the probe."""
    cart.cpu.mem_write(RAM, bytes(ram[0x24:0x28])+image[0x3f2b1:0x3f2b5])
    result = cart.call("eb_stat_growth", RAM, r["a"], word(ram, r["d"]+14), RAM+4)
    return result, cart.cpu.mem_read(RAM, 4).hex()


class OpeningEvents:
    """Carry one native ring across contacts, without reseeding it from SNES."""
    QUEUE, STATE = RAM+0x2000, RAM+0x2100

    def __init__(self, game, carts, report):
        self.game, self.carts, self.report = game, carts, report
        self.offset = self.elapsed = 0
        report["event_fields"] = 0
        report["contacts"] = []
        for cart in carts:
            if (not cart.call("eb_intro_prepare", self.QUEUE, int(game == "ebgsb"), 1)
                    or not cart.call("eb_queue_take", self.QUEUE, 8,
                                     0xf3ffa6 if game == "ebbr" else 0xc5e70b)):
                raise ProbeError(f"{game} {cart.digest}: cold event initialization failed")
            cart.call("eb_opening_control", self.QUEUE, self.STATE)

    def contact(self, scene, tick, offset):
        self.offset, self.elapsed = offset, 0
        self.report["contacts"].append((scene, tick, offset))

    def check(self, scene, tick, ram):
        # Flags 828 and 517 are in different games. Do not project the
        # other game's unrelated flag, even if its number also exists.
        lamp = self.game == "ebbr"
        flag = (828 if lamp else 517)-1
        expected = (queue_snapshot(ram)[8:-8].hex(), word(ram, 0x5dc2),
                    (ram[0x9c08+flag//8] >> (flag & 7)) & 1)
        for cart in self.carts:
            if self.offset and not cart.call("eb_door_step", self.QUEUE, self.STATE,
                                             self.offset, self.elapsed):
                raise ProbeError(f"{self.game} {scene}+{tick} {cart.digest}: rejected "
                                 f"door {self.offset:#x}+{self.elapsed}")
            state = cart.cpu.mem_read(self.STATE, 28)
            actual = (cart.cpu.mem_read(self.QUEUE, 32).hex(), word(state, 8),
                      word(state, 26 if lamp else 24))
            if actual != expected:
                raise ProbeError(f"{self.game} {scene}+{tick} {cart.digest} door "
                                 f"{self.offset:#x}+{self.elapsed}: expected {expected}, got {actual}")
        self.elapsed += 1
        self.report["event_fields"] += 1


def linked_entries(image):
    return {leaf.start: (leaf.end-1, leaf.ret) for leaf in field_leaves(image)+queue_leaves()} | {
        0xc06aca: (0xc06b20, "RTS"), 0xc06b3d: (0xc06bfe, "RTL")}


def watch_batches(image, automatic):
    linked = linked_entries(image)
    pending = {name: row for name, row in automatic.items() if row[0].start not in linked}
    capacity = MAXWATCH-1  # one route anchor, then entries and all exit PCs
    if 2*len(linked) > capacity:
        raise ProbeError("linked calls exceed SNES watch capacity")
    # Routines with a common epilogue must be watched together: entering
    # a suffix by fallthrough does not push a new return address.
    groups = []
    for name, row in pending.items():
        leaf = row[0]
        exits = set(leaf.exits or (leaf.end-1,))
        group = {name: row}
        # Merge transitively: a two-return function can share either
        # return with another entry, even if their final PCs differ.
        for other, members in groups[:]:
            if exits & other:
                groups.remove((other, members))
                exits.update(other)
                group.update(members)
        groups.append((exits, group))
    batch, used = {}, 2*len(linked)
    for exits, group in groups:
        size = len(group)+len(exits)
        if size > capacity:
            raise ProbeError("shared exits exceed SNES watch capacity")
        if size+used > capacity:
            yield batch
            batch, used = {}, 0
        batch.update(group)
        used += size
    yield batch


def descendants(leaf):
    for child in leaf.callees.values():
        yield child.start
        yield from descendants(child)


def play(emu, game, image, automatic, machine, carts, report, *, probes_only=False):
    """Watch entry and the actual return opcode on every call."""
    emu.unwatch()
    linked = {} if probes_only else linked_entries(image)
    entry = {pc: {end} for pc, (end, _) in linked.items()}
    returns = {pc: ret for pc, (_, ret) in linked.items()}
    slots = {}
    nested = NESTED.copy()
    for leaf, _, cells in automatic.values():
        slots[leaf.start] = leaf, cells
        entry[leaf.start] = set(leaf.exits or (leaf.end-1,))
        returns[leaf.start] = leaf.ret
        nested[leaf.start] = set(descendants(leaf))
    ebb = game == "ebbr"
    anchor, anchor_tick = ANCHORS[game]
    for pc in dict.fromkeys((anchor, *entry, *sorted(set().union(*entry.values())))):
        emu.watch(pc)
    active = []
    events = None
    counts = report.setdefault("calls", Counter())
    first = report.setdefault("first_entry", {})
    callers = report.setdefault("callers", {})
    report["anchor"] = f"${anchor:06X}"
    if not probes_only:
        report["linked"] = [f"${pc:06X}" for pc in linked]
        report["pending_inputs"] = 0
        report["filters"] = []
    routes = (AFTER_ROLL, BEDROOM, LAMP, SWIRL, BATTLE, TARGET) if ebb else (DOORS, REEXIT)
    report["routes"] = {route.name: route.segments for route in routes}

    def step(scene, tick, keys):
        while hit := emu.step(keys):
            pc = hit.pc
            if pc == anchor:
                if scene != "review" or active or tick != anchor_tick:
                    raise ProbeError(f"{game} anchor ${anchor:06X}: expected review+{anchor_tick}, "
                                     f"got {scene}+{tick}")
                return True
            r, ram = emu.regs(), emu.wram
            where = f"{game} {scene}+{tick} keys={keys} ${pc:06X}"
            widths = slots[pc][0].entry_m if pc in slots else (16,)
            if (r["pbpc"] != pc or r["e"] or r["db"] != 0x7e or r["p"] & 8
                    or (8 if r["m8"] else 16) not in widths or r["x8"] or not 0x100 <= r["d"] < 0x1ff0):
                raise ProbeError(f"{where}: invalid live contract {r}")
            # A shared RTS/RTL can be an independent entry or the end of
            # the active call. Only a new stack frame is another invocation.
            returning = (active and pc in entry[active[-1][0]] and active[-1][1]["s"] == r["s"])
            if pc in entry and not returning:
                if (active and active[-1][0] < pc and entry[pc] <= entry[active[-1][0]]
                        and active[-1][1]["s"] == r["s"]):
                    continue  # Checked as part of the complete outer function.
                if active and pc not in nested.get(active[-1][0], ()):
                    raise ProbeError(f"{where}: unexpected nested call")
                name = f"${pc:06X}"
                site = caller_site(image, ram, pc, r["s"], returns[pc])
                if pc == 0xc06b3d:
                    report["filters"].append((scene, tick, site))
                first.setdefault(name, dict(scene=scene, tick=tick, d=r["d"], s=r["s"]))
                inputs = dict(caller=site, a=r["a"], x=r["x"], y=r["y"], d=r["d"])
                if pc in slots:
                    leaf, cells = slots[pc]
                    values = tuple(word(ram, p) for p in leaf.addresses(cells, r["d"]))
                    inputs["flags"] = r["p"] & 0xc3
                    inputs["words"] = values
                    results = {machine.digest: native_result(machine, f"leaf_{pc:06x}",
                                                             r["a"], r["x"], r["y"], values,
                                                             r["d"], r["p"])}
                    if pc == 0xc1d08b:
                        results.update({cart.digest: growth_result(cart, image, r, ram) for cart in carts})
                else:
                    if pc == 0xc0404f:
                        inputs.update(pad=word(ram, 0x65), pending=word(ram, 0x5d9a))
                        report["pending_inputs"] += int(bool(inputs["pending"]))
                    elif pc == 0xc054c9:
                        inputs.update(ring_sha256=sha256(ram[0xe000:0xf000]).hexdigest(),
                                      contact=bytes(ram[0x5da8:0x5dac]).hex())
                    elif pc == 0xc06aca:
                        if events is None:
                            raise ProbeError(f"{where}: door before field control")
                        events.contact(scene, tick, r["a"])
                        inputs.update(door=door_snapshot(ram).hex())
                    else:
                        inputs.update(queue=queue_snapshot(ram).hex())
                        if pc == 0xc064e3:
                            inputs.update(script=unpack_from("<I", ram, r["d"]+14)[0])
                    results = {cart.digest: linked_result(cart, pc, r, ram) for cart in carts}
                active.append((pc, r, inputs, results, where))
                if pc not in entry[pc]:
                    continue
                # A bare RTS/RTL has one watch that is both entry and exit.
            if not active:
                raise ProbeError(f"{where}: unmatched return")
            start, before, inputs, results, origin = active.pop()
            if pc not in entry[start] or (r["d"], r["s"]) != (before["d"], before["s"]):
                raise ProbeError(f"{origin}: bad return at {where}")
            addresses = ()
            if start in slots:
                leaf, cells = slots[start]
                addresses = leaf.addresses(cells, r["d"])
            expected = source_result(start, r, ram, addresses)
            for digest, actual in results.items():
                projected = expected
                if start == 0xc1d08b and digest != machine.digest:
                    projected = r["a"], bytes(ram[0x24:0x28]).hex()
                    report.setdefault("linked_growth", Counter())[digest] += 1
                if projected != actual:
                    raise ProbeError(f"{origin} {inputs} {digest}: expected {projected}, got {actual}")
            counts[f"${start:06X}"] += 1
            report.setdefault("returns", {}).setdefault(f"${start:06X}", Counter())[f"${pc:06X}"] += 1
            callers.setdefault(f"${start:06X}", Counter())[inputs["caller"]] += 1
        return False

    # Same +200 review confirmation and first completed field as the
    # graphics converter. Never read saved emulator state or seek a match.
    for tick in range(anchor_tick+1):
        if step("review", tick, "a" if tick == 200 else 0):
            report["anchor_tick"] = tick
            break
    else:
        raise ProbeError(f"{game}: missing route anchor ${anchor:06X}")
    if not ebb:
        for tick in range(ROOM_SAMPLES[-1]+1):
            step("onett", tick, 0)
    walk_entry = None
    for route in routes:
        if route.game != game:
            raise ProbeError(f"{game}: wrong route {route.name}")
        if not probes_only and route.name in ("first-room", "door"):
            walk_entry = emu.save_state()
        if not probes_only and route.name in ("lamp", "door"):
            events = OpeningEvents(game, carts, report)
        for tick, keys, _ in route.steps():
            step(route.name, tick, keys)
            if events is not None:
                events.check(route.name, tick, emu.wram)
    if active:
        raise ProbeError(f"{game}: incomplete leaf at route end")
    if not probes_only and report["pending_inputs"] != (0 if ebb else 7):
        raise ProbeError(f"{game}: unexpected pending input count {report['pending_inputs']}")
    for pc, expected in REQUIRED[game].items():
        if pc not in entry:
            continue
        actual = counts[f"${pc:06X}"]
        if actual != expected:
            raise ProbeError(f"{game} ${pc:06X}: expected {expected} live calls, got {actual}")
    report.setdefault("unobserved", []).extend(f"${pc:06X}" for pc in entry if f"${pc:06X}" not in counts)
    report.setdefault("watch_batches", []).append([f"${pc:06X}" for pc in entry])
    if walk_entry is not None:
        check_paths(emu, game, walk_entry, carts, report)


def check_live(report):
    compiled = json.loads((BUILD / "recompile.json").read_text())
    carts = (Cartridge(MENU_CART, BUILD / "menu-cart.elf"),
             Cartridge(PROBE_CART, BUILD / "menu-probe.elf"))
    report.update(standalone=carts[0].digest, probe=carts[1].digest)
    if carts[0].digest == carts[1].digest:
        raise ProbeError("standalone and fixture links must be distinct")
    for game, image in verified_images():
        automatic, _ = discover(image)
        path = BUILD / f"{game}-routines"
        machine = Thumb(path.with_suffix(".elf"), path.with_suffix(".bin").read_bytes())
        current = dict(patch_sha256=sha256(image).hexdigest(), thumb_sha256=machine.digest)
        report["games"][game] = current
        prior = compiled["games"][game]
        if (compiled["status"] != "passed" or set(prior["automatic"]) != set(automatic)
                or any(prior[k] != v for k, v in current.items())):
            raise ProbeError(f"{game}: stale probe link; rerun collection-recompile")
        for index, batch in enumerate(watch_batches(image, automatic)):
            captures(game, suggestions(game, image),
                     lambda emu: play(emu, game, image, batch, machine, carts, current,
                                      probes_only=index != 0))
            if len(current.get("watch_batches", [])) != index+1:
                raise ProbeError(f"{game}: live replay did not finish")
        watched = [pc for batch in current["watch_batches"] for pc in batch]
        entries = set(linked_entries(image)) | {leaf.start for leaf, _, _ in automatic.values()}
        if "walk_paths" not in current:
            raise ProbeError(f"{game}: missing generated movement checks")
        if (len(watched) != len(entries) or set(watched) != {f"${pc:06X}" for pc in entries}
                or REQUIRED[game].keys()-entries):
            raise ProbeError(f"{game}: incomplete or duplicate live watch coverage")
        counts = current["calls"]
        if current.get("linked_growth") != {cart.digest: REQUIRED[game][0xc1d08b] for cart in carts}:
            raise ProbeError(f"{game}: incomplete live growth coverage")
        linked = sum(counts[name] for name in current["linked"])
        print(f"{game}: {linked} live field calls per link, {sum(counts.values())-linked} "
              "live automatic probe calls matched")
        required = ([("lamp", 30, 0xe48)] if game == "ebbr" else
                    [("door", 96, 0x615), ("door", 301, 0x4da), ("lit-exit", 0, 0x615)])
        if current.get("contacts") != required:
            raise ProbeError(f"{game}: expected {required}, got {current.get('contacts')}")
        # The three scripted Onett map changes drain the queue too, via
        # a different JSL from the three player-triggered upstairs warps.
        filters = [] if game == "ebbr" else [
            *(("onett", t, "$C1BCF7") for t in (862, 1693, 2893)),
            ("door", 98, "$C06CB0"), ("door", 302, "$C06CB0"), ("lit-exit", 2, "$C06CB0")]
        if current["filters"] != filters:
            raise ProbeError(f"{game}: expected filter calls {filters}, got {current['filters']}")
    if set(report["games"]) != set(REQUIRED):
        raise ProbeError("both titles required for live comparison")


if __name__ == "__main__":
    with comparison_report(BUILD / "live-calls.json") as results:
        check_live(results)
