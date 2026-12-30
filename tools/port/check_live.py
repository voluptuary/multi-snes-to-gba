"""Drive native probes from real patched calls, without reset-shim inputs."""
from collections import Counter
from hashlib import sha256
import json
from struct import unpack_from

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


# Per-title baselines are intentionally different. Counts include repeated
# calls in one field; a silently shortened route must not pass.
REQUIRED = {
    "ebbr": {0xc06aca: 1, 0xc064e3: 2, 0xc0404f: 287, 0xc054c9: 1088, 0xc14012: 12,
             0xc14049: 11, 0xc0263d: 120, 0xc4fb42: 7, 0xc2effd: 3, 0xc2f04e: 1},
    "ebgsb": {0xc06aca: 3, 0xc06b3d: 6, 0xc064e3: 6, 0xc06537: 1, 0xc0654e: 1,
              0xc0404f: 1060, 0xc054c9: 410, 0xc14012: 15, 0xc14049: 15,
              0xc00434: 1920, 0xc4fb42: 4, 0xc00aa1: 6},
}
ANCHORS = {"ebbr": (0xc49e58, 4309), "ebgsb": (0xc1ff2a, 389)}
NESTED = {0xc06aca: {0xc064e3}, 0xc06b3d: {0xc064e3, 0xc06537, 0xc0654e}}


def word(ram, addr):
    return unpack_from("<H", ram, addr)[0]


def caller_site(image, ram, pc, stack, ret):
    """Verify the stacked return points back to a direct call in this patch."""
    long = ret == "RTL"
    if ret not in ("RTS", "RTL") or not 0 <= stack <= 0x1fff-(3 if long else 2):
        raise ProbeError(f"${pc:06X}: invalid {ret} caller stack ${stack:04X}")
    bank = ram[stack+3] if long else pc >> 16
    # Both instructions push the address of the final operand byte.
    offset = word(ram, stack+1) - (3 if long else 2)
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
    if pc == 0xc064e3:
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
    if pc in (0xc064e3, 0xc06537, 0xc0654e):
        result = None
        if pc == 0xc06537:
            result = r["a"]
        elif pc == 0xc0654e:
            result = unpack_from("<I", ram, r["d"]+6)[0]
        return result, queue_snapshot(ram).hex()
    return r["a"], r["x"], r["y"], r["p"] & 0xc3, *(word(ram, p) for p in slots)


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


def play(emu, game, image, automatic, machine, carts, report):
    """Watch entry and the actual return opcode after PLD on every call."""
    emu.unwatch()
    linked_leaves = field_leaves(image)+queue_leaves()
    entry = {leaf.start: leaf.end-1 for leaf in linked_leaves}
    returns = {leaf.start: leaf.ret for leaf in linked_leaves}
    entry.update({0xc06aca: 0xc06b20, 0xc06b3d: 0xc06bfe})
    returns.update({0xc06aca: "RTS", 0xc06b3d: "RTL"})
    slots = {}
    for leaf, _, cells in automatic.values():
        slots[leaf.start] = cells
        entry[leaf.start] = leaf.end-1
        returns[leaf.start] = leaf.ret
    ebb = game == "ebbr"
    anchor, anchor_tick = ANCHORS[game]
    for pc in (anchor, *entry, *entry.values()):
        emu.watch(pc)
    active = []
    events = None
    counts = Counter()
    report["calls"] = counts
    report["first_entry"] = first = {}
    report["callers"] = callers = {}
    report["anchor"] = f"${anchor:06X}"
    report["linked"] = [f"${pc:06X}" for pc in entry if pc not in slots]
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
            if (r["pbpc"] != pc or r["e"] or r["db"] != 0x7e or r["p"] & 8
                    or r["m8"] or r["x8"] or not 0x100 <= r["d"] < 0x1ff0):
                raise ProbeError(f"{where}: invalid live contract {r}")
            if pc in entry:
                if active and pc not in NESTED.get(active[-1][0], ()):
                    raise ProbeError(f"{where}: unexpected nested call")
                name = f"${pc:06X}"
                site = caller_site(image, ram, pc, r["s"], returns[pc])
                if pc == 0xc06b3d:
                    report["filters"].append((scene, tick, site))
                first.setdefault(name, dict(scene=scene, tick=tick, d=r["d"], s=r["s"]))
                inputs = dict(caller=site, a=r["a"], x=r["x"], y=r["y"], d=r["d"])
                if pc in slots:
                    values = tuple(word(ram, p) for p in slots[pc])
                    inputs["words"] = values
                    results = {machine.digest: native_result(machine, f"leaf_{pc:06x}",
                                                            r["a"], r["x"], r["y"], values, r["d"])}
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
                continue
            if not active:
                raise ProbeError(f"{where}: unmatched return")
            start, before, inputs, results, origin = active.pop()
            if pc != entry[start] or (r["d"], r["s"]) != (before["d"], before["s"]):
                raise ProbeError(f"{origin}: bad return at {where}")
            expected = source_result(start, r, ram, slots.get(start, ()))
            for digest, actual in results.items():
                if expected != actual:
                    raise ProbeError(f"{origin} {inputs} {digest}: expected {expected}, got {actual}")
            counts[f"${start:06X}"] += 1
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
    for route in routes:
        if route.game != game:
            raise ProbeError(f"{game}: wrong route {route.name}")
        if route.name in ("lamp", "door"):
            events = OpeningEvents(game, carts, report)
        for tick, keys, _ in route.steps():
            step(route.name, tick, keys)
            if events is not None:
                events.check(route.name, tick, emu.wram)
    if active:
        raise ProbeError(f"{game}: incomplete leaf at route end")
    if report["pending_inputs"] != (0 if ebb else 7):
        raise ProbeError(f"{game}: unexpected pending input count {report['pending_inputs']}")
    for pc, expected in REQUIRED[game].items():
        actual = counts[f"${pc:06X}"]
        if actual != expected:
            raise ProbeError(f"{game} ${pc:06X}: expected {expected} live calls, got {actual}")
    report["unobserved"] = [f"${pc:06X}" for pc in entry if f"${pc:06X}" not in counts]
    linked = sum(counts[name] for name in report["linked"])
    print(f"{game}: {linked} live field calls per link, {sum(counts.values())-linked} "
          "live automatic probe calls matched")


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
        captures(game, suggestions(game, image),
                 lambda emu: play(emu, game, image, automatic, machine, carts, current))
        if "unobserved" not in current:
            raise ProbeError(f"{game}: live replay did not finish")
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
