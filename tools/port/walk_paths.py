"""Generate short field-control branches from a fresh, title-local SNES boot."""
from collections import Counter
from hashlib import sha256
from itertools import product
from struct import unpack_from

from tools.port.fidelity import Route
from tools.port.routine_probe import ProbeError, RAM


def paths(game):
    headings = ["+".join(filter(None, pair))
                for pair in product(("", "up", "down"), ("", "left", "right")) if any(pair)]
    for first, second in product(headings, repeat=2):
        yield Route(game, f"{first}/{second}", ((8, first), (8, second), (2, "")), tuple(range(18)))


def check_paths(emu, game, state, carts, report):
    emu.unwatch()
    emu.load_state(state)
    origin = bytes(emu.wram[0x9875:0x987d])
    ring = bytes(emu.wram[0xe000:0xf000])
    symbol = {"ebbr": "intro_collision", "ebgsb": "onett_collision"}[game]
    if not carts or any(emu.wram[0x5d9a:0x5d9c]):
        raise ProbeError(f"{game}: missing native link or interaction pending at walk entry")
    report["walk_paths"] = summary = dict(
        origin=unpack_from("<II", origin), ring_sha256=sha256(ring).hexdigest(),
        routes={}, fields=0, outcomes=Counter())
    for cart in carts:
        actual = cart.cpu.mem_read(cart.symbols[symbol], len(ring))
        if actual != ring:
            offset = next(i for i, (a, b) in enumerate(zip(ring, actual)) if a != b)
            raise ProbeError(f"{game} {cart.digest} {symbol}+{offset}: "
                             f"expected {ring[offset]}, got {actual[offset]}")
    for route in paths(game):
        emu.load_state(state)
        if bytes(emu.wram[0x9875:0x987d]) != origin or route.name in summary["routes"]:
            raise ProbeError(f"{game} {route.name}: invalid branch start")
        summary["routes"][route.name] = route.segments
        for cart in carts:
            cart.cpu.mem_write(RAM, origin)
        for tick, buttons, keys in route.steps():
            emu.step(buttons)
            # $C0:449B commits the two 16.16 words and movement bit in
            # this input field. Display scroll and pose lag are separate.
            expected = (*unpack_from("<II", emu.wram, 0x9875), unpack_from("<H", emu.wram, 0x9885)[0])
            if any(emu.wram[0x5d9a:0x5d9c]) or expected[2] > 1:
                raise ProbeError(f"{game} {route.name}+{tick}: left free-walk scope")
            for cart in carts:
                direction = cart.call("eb_field_direction", keys, 0)
                moved = cart.call("eb_walk_field", RAM, cart.symbols[symbol], direction,
                                  cart.symbols[game+"_objects"])
                actual = (*unpack_from("<II", cart.cpu.mem_read(RAM, 8)), moved)
                if actual != expected:
                    summary["divergence"] = dict(route=route.name, tick=tick, keys=keys,
                                                 link=cart.digest, expected=expected, actual=actual)
                    raise ProbeError(f"{game} {cart.digest} $C0:449B {route.name}+{tick} keys={keys}: "
                                     f"expected {expected}, got {actual}")
            summary["fields"] += 1
            summary["outcomes"]["released" if not keys else "moved" if expected[2] else "blocked"] += 1
    if (len(summary["routes"]) != 64 or summary["fields"] != 64*18
            or set(summary["outcomes"]) != {"released", "moved", "blocked"}):
        raise ProbeError(f"{game}: incomplete walk path coverage")
    print(f"{game}: {summary['fields']} generated movement fields per link, {dict(summary['outcomes'])}")
