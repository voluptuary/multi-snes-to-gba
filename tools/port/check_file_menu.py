"""Trace the two patches' file menu decisions with synthetic in-memory SRAM."""
from collections import Counter
from ctypes import (CDLL, POINTER, Structure, byref, c_int16, c_uint8, c_uint16, c_uint32,
                    memset, sizeof)
from struct import unpack_from

from tools.emu.frontend import Emulator
from tools.port.menu_probe import growth_data
from tools.port.reset_contracts import ROOT, verified_images


class Row(Structure):
    _fields_ = [("parameter", c_uint16), ("occupied", c_uint8), ("name", c_uint8 * 6)]


class LoadStage(Structure):
    _fields_ = [("first", c_uint8 * 0x1d9), ("second", c_uint8 * 0x2ba),
                ("third", c_uint8 * 0x9d), ("pointer", c_uint16 * 2)]


def trace_actions(emu, stride, lib, cart, choice):
    """Select file 1, copy to 2, then confirm erase of file 1."""
    emu.unwatch()
    copy, erase, menu = 0xef0c15, 0xef0bfa, 0xc1ed5b
    actions, offer_copy, targets, confirm = 0xc1f07e, 0xc1f0df, 0xc1f14f, 0xc1f2a8
    for pc in (copy, erase, menu, actions, offer_copy, targets, confirm):
        emu.watch(pc)
    # Copy fills the last empty row. With Copy hidden, one Right now
    # selects Delete instead of two.
    keys = {900: "a", 950: "right", 990: "a", 1040: "a", 1100: "a",
            1140: "right", 1220: "a", 1260: "down", 1300: "a"}
    expected = [actions, offer_copy, targets, copy, menu, actions, confirm, erase, menu]
    initial = bytes(emu.sram[:8192])
    prefix = (c_uint8 * 20).from_buffer_copy(initial[:20])
    lib.eb_slot_copy.argtypes = [POINTER(c_uint8), c_uint32, c_uint32, c_uint32]
    lib.eb_slot_erase.argtypes = [POINTER(c_uint8), c_uint32, c_uint32, POINTER(c_uint8)]
    other = (1-choice)*8192
    cart[other:other+8192] = b"\xa5" * 8192
    while emu.frame < 1400:
        hit = emu.step(keys.get(emu.frame, 0))
        if not hit:
            continue
        regs = emu.regs()
        if (hit.pc != expected.pop(0) or regs["pbpc"] != hit.pc or regs["db"] != 0x7e
                or regs["m8"] or regs["x8"] or regs["e"]):
            raise ValueError(f"unexpected action state {hit} {regs}")
        if hit.pc == copy and (regs["a"], regs["x"]) != (1, 0):
            raise ValueError("unexpected copy direction")
        if hit.pc == erase and regs["a"] != 0:
            raise ValueError("unexpected erase target")
        if hit.pc == menu:
            ok = (lib.eb_slot_copy(cart, choice, 0, 1) if expected else
                  lib.eb_slot_erase(cart, choice, 0, prefix))
            if not ok or bytes(cart[other:other+8192]) != b"\xa5" * 8192:
                raise ValueError("native action failed or modified the other game")
            if bytes(cart[choice*8192:(choice+1)*8192]) != bytes(emu.sram[:8192]):
                raise ValueError("native action differs from original patch")
            pair = 2 * stride
            blank = initial[:20].ljust(stride, b"\0") * 2
            first = initial[:pair] if expected else blank
            if bytes(emu.sram[:8192]) != first + initial[:pair] + initial[2*pair:]:
                raise ValueError("unexpected save changes after menu action")
            if not expected:
                return
    raise ValueError("file action trace incomplete")


def check(game, image):
    lib = CDLL(str(ROOT / "build/eb-reset-test.so"))
    row_fn = lib.eb_file_row
    row_fn.argtypes = [POINTER(c_uint8), c_uint32, c_uint32, POINTER(Row)]
    row_fn.restype = c_uint32
    load_fn = lib.eb_load_slot
    load_fn.argtypes = [POINTER(c_uint8), c_uint32, c_uint32, POINTER(LoadStage)]
    load_fn.restype = c_uint32
    third_len = 0x9d if game == "ebbr" else 0x4d
    choice = {"ebbr": 0, "ebgsb": 1}[game]
    cart = (c_uint8 * 16384)()
    bad = LoadStage()
    memset(byref(bad), 0x5a, sizeof(bad))
    if (load_fn(None, 0, 0, byref(bad)) or load_fn(cart, 2, 0, byref(bad))
            or load_fn(cart, 0, 3, byref(bad)) or bytes(bad) != b"\x5a" * sizeof(bad)):
        raise ValueError(f"{game}: native load accepted invalid input or modified output")
    emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=False)
    try:
        menu, load, check_byte, occupied, blank = 0xc1ed5b, 0xef0a68, 0xc1ed7a, 0xc1ed82, 0xc1ede1
        ready = 0xc1ee28
        loop = 0xc1f805
        for pc in (loop, menu, load, check_byte, occupied, blank, ready):
            emu.watch(pc)
        expected = [loop, menu]
        probes = (1, 0, 255)
        for value in probes:
            expected.extend((load, check_byte, occupied if value else blank, ready))
        slot = -1
        for _ in range(1800):
            hit = emu.step("start" if emu.frame < 790 and emu.frame % 30 < 4 else 0)
            if not hit:
                continue
            regs = emu.regs()
            if (hit.pc != expected.pop(0) or regs["pbpc"] != hit.pc or regs["db"] != 0x7e
                    or regs["m8"] != (hit.pc == loop) or regs["x8"] or regs["e"]):
                raise ValueError(f"{game}: unexpected file menu state {hit} {regs}")
            if hit.pc == menu:
                # After validation: isolate the branch from checksum handling.
                stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
                offset = 0x4a if game == "ebbr" else 0x51
                # Full distinct bodies exercise every $EF:0A68 copy byte.
                for i in range(3):
                    for copy in range(2):
                        start = (2*i+copy)*stride
                        # Preserve the 20-byte prefix used by erase; the
                        # loader starts at record offset $20 anyway.
                        emu.sram[start+0x20:start+stride] = bytes(
                            (0x31 + 7*i + 13*copy + 17*j) & 255
                            for j in range(0x20, stride))
                for i, value in enumerate(probes):
                    start = 2*i*stride
                    emu.sram[start + offset] = value
                    emu.sram[start + offset+1] = 255
                    emu.sram[(2*i+1)*stride + offset] = int(not value)
                    emu.sram[start+0x1f8] = i+3
                    name = start + stride - 29
                    emu.sram[name:name+6] = bytes((0x71+i, 0x72, 0, 0x74, 0x75, 0x76))
                cart[choice*8192:(choice+1)*8192] = bytes(emu.sram[:8192])
            elif hit.pc == load:
                slot += 1
                if regs["a"] != slot:
                    raise ValueError(f"{game}: wrong source slot")
                # Snapshot the tail that EBGSB's shorter third copy must not touch.
                tail_before = bytes(emu.read(0x7eb600, 0x9d))
            elif hit.pc == check_byte:
                stage = LoadStage()
                memset(byref(stage), 0xa5, sizeof(stage))
                if not load_fn(cart, choice, slot, byref(stage)):
                    raise ValueError(f"{game}: native load rejected slot {slot}")
                first = bytes(emu.read(0x7e97f5, 0x1d9))
                second = bytes(emu.read(0x7e99ce, 0x2ba))
                third = bytes(emu.read(0x7eb600, 0x9d))
                pointer = bytes(emu.read(0x7e00a7, 4))
                packed = b"".join(n.to_bytes(2, "little") for n in stage.pointer)
                if (bytes(stage.first) != first or bytes(stage.second) != second or
                        bytes(stage.third[:third_len]) != third[:third_len] or
                        bytes(stage.third[third_len:]) != b"\xa5" * (0x9d - third_len) or
                        third[third_len:] != tail_before[third_len:] or
                        packed != pointer):
                    raise ValueError(f"{game}: staged payload {slot} differs from patch")
            elif hit.pc in (occupied, blank) and regs["a"] != probes[slot]:
                raise ValueError(f"{game}: wrong occupancy byte")
            elif hit.pc == ready:
                row = Row()
                flag = emu.u8(0x7eb49e+slot)
                name = emu.read(0x7e9ca2, 6) if flag else bytes(6)
                if (not row_fn(cart, choice, slot, row) or row.occupied != flag
                        or row.parameter != emu.u16(regs["d"]+0x1c) or bytes(row.name) != name):
                    raise ValueError(f"{game}: native row {slot} differs from patch")
            if not expected:
                trace_actions(emu, stride, lib, cart, choice)
                print(f"{game}: file rows, copy and confirmed erase verified")
                return
        raise ValueError(f"{game}: did not reach ${expected[0]:06X}")
    finally:
        emu.close()


def check_setup(game, image, changed):
    """Capture the empty-file path through text, sound and window choices."""
    emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=False)
    try:
        keys = {900: "a", 970: "a", 1040: "a", 1110: "a"}
        if changed:
            keys.update({940: "down", 1010: "down", 1080: "down"})
        options = (3, 2, 2) if changed else (2, 1, 1)
        stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
        mirrors = {}
        sequence = []
        for pc, end, option in zip((0xc1f497, 0xc1f616, 0xc1f6e3),
                                   (0xc1f8c4, 0xc1f8dc, 0xc1f8ed), options):
            sequence.extend(((pc, None), (0xef0a4d, 0), (0xef088f, 0), (0xef088f, 1), (end, option)))
        for pc in sorted({pc for pc, _ in sequence}):
            emu.watch(pc)
        for _ in range(1500):
            hit = emu.step("start" if emu.frame < 790 and emu.frame % 30 < 4 else keys.get(emu.frame, 0))
            if not hit:
                continue
            pc, a = sequence.pop(0)
            r = emu.regs()
            if (r["pbpc"] != pc or r["db"] != 0x7e or r["m8"] or r["x8"] or r["e"]
                    or (a is not None and r["a"] != a)):
                raise ValueError(f"{game}: unexpected setup entry {hit} {r}")
            if pc == 0xef088f:
                mirrors[a] = emu.read(0x7e00a7, 4)
            if pc in (0xc1f8c4, 0xc1f8dc, 0xc1f8ed):
                for copy in range(2):
                    record = bytes(emu.sram[copy*stride:(copy+1)*stride])
                    parity = 0
                    for i in range(32, stride, 2):
                        parity ^= int.from_bytes(record[i:i+2], "little")
                    if (record[0x1f4:0x1f8] != mirrors[copy]
                            or int.from_bytes(record[28:30], "little") != sum(record[32:]) & 65535
                            or int.from_bytes(record[30:32], "little") != parity):
                        raise ValueError(f"{game}: bad setup record {copy}")
                    if not sequence and tuple(record[i] for i in (0xe1, 0xe2, 0x1f8)) != options:
                        raise ValueError(f"{game}: wrong setup values")
            if not sequence:
                print(f"{game}: setup {options} verified in both records")
                return
        raise ValueError("setup trace incomplete")
    finally:
        emu.close()


class MemberSeed(Structure):
    _fields_ = [("level", c_uint16), ("experience", c_uint16),
                ("scale", c_uint16), ("items", c_uint8 * 14)]


class GameSeed(Structure):
    _fields_ = [("x", c_uint16), ("y", c_uint16), ("cash", c_uint16),
                ("party", MemberSeed * 4)]


class Member(Structure):
    _fields_ = [("experience", c_uint32), ("hp", c_uint16), ("pp", c_uint16),
                ("level", c_uint8), ("stats", c_uint8 * 7)]


class Party(Structure):
    _fields_ = [("random", c_uint16), ("auxiliary", c_uint16), ("members", Member * 4)]


def check_growth(lib, game, image, seed, levels):
    trial = GameSeed.from_buffer_copy(seed)
    trial.party[3].experience = 0
    data = growth_data(image)
    for level, (rng, record) in enumerate(levels, 1):
        party = Party()
        party.random = int.from_bytes(levels[0][0][:2], "little")
        party.auxiliary = int.from_bytes(levels[0][0][2:], "little")
        trial.party[3].level = level
        if not lib.eb_party_init(byref(party), byref(trial), data, int(game == "ebgsb")):
            raise ValueError(f"{game}: rejected level {level}")
        member = party.members[3]
        if (bytes(party)[:4] != rng or member.level != record[5]
                or bytes(member)[4:8] != record[10:14]
                or bytes(member.stats) != record[28:35]):
            raise ValueError(f"{game}: growth mismatch at level {level}")
    party.random = int.from_bytes(levels[0][0][:2], "little")
    party.auxiliary = int.from_bytes(levels[0][0][2:], "little")
    if not lib.eb_party_init(byref(party), byref(seed), data, int(game == "ebgsb")):
        raise ValueError(f"{game}: rejected new game")
    return party


def replay_new_game(lib, game, image, presses, expected, speed):
    """Replay accepted keys, starting from blank SRAM, without injecting RNG."""
    choice = int(game == "ebgsb")
    prefix = image[0x2f0591:0x2f05a5]
    cart = (c_uint8 * 16384)()
    scratch = (c_uint8 * (2*0x550))()
    menu = (c_uint32 * 256)()
    if (lib.eb_save_startup(cart, choice, prefix, scratch) == 8
            or lib.eb_menu_open(menu, cart, choice, prefix)):
        raise ValueError("native menu startup failed")
    from tools.port.menu_art import suggestions
    defaults = bytes(suggestions(game, image))
    p = int.from_bytes(image[0x3f054:0x3f058], "little") & 0x3fffff
    widths = image[p:p+96]
    lib.eb_menu_name_data.restype = None
    lib.eb_menu_name_data(menu, defaults, widths)

    def tap(key, result=0):
        if lib.eb_menu_keys(menu, key) != result or lib.eb_menu_keys(menu, 0):
            raise ValueError(f"unexpected native menu result for {key}")

    tap(1, 1)
    if lib.eb_menu_begin_setup(menu, scratch):
        raise ValueError("native setup failed")
    if speed != 2:
        tap(64 if speed == 1 else 128)
    for _ in range(3):
        tap(1)
    saved = bytes(cart)
    for _ in range(7 if choice else 5):
        if not presses:
            tap(64)
            tap(1)
        for _ in range(presses):
            tap(1)
        tap(8)
    lib.eb_menu_confirm.restype = POINTER(Party)
    for _ in range(2):
        party = lib.eb_menu_confirm(menu, image[0x15f5f5:0x15f645], growth_data(image))
        if not party or bytes(party.contents) != bytes(expected) or bytes(cart) != saved:
            raise ValueError(f"{game}: menu-to-party mismatch after {presses} presses")
        tap(2)


class Queue(Structure):
    _fields_ = [("scripts", c_uint32 * 4), ("kinds", c_uint16 * 4),
                ("read", c_uint16), ("write", c_uint16),
                ("current", c_uint16), ("pending", c_uint16)]


class Intro(Structure):
    _fields_ = [("queue", Queue), ("foreground", c_uint32), ("text_rate", c_uint32),
                ("x", c_uint16), ("y", c_uint16), ("direction", c_uint16),
                ("actor_flags", c_uint16), ("text_index", c_uint16),
                ("text_delay", c_uint16), ("intro_mode", c_uint16), ("flags", c_uint8 * 59),
                ("phase", c_uint8), ("caller", c_uint32), ("resume", c_uint32),
                ("scene_text", c_uint32), ("bg_a", c_uint16), ("bg_b", c_uint16),
                ("scroll", c_uint16), ("scroll_y", c_uint16)]


def trace_foreground(emu, game, image, lib, intro):
    """Compare scene requests, then supply the load barrier from the SNES."""
    ebb = game == "ebbr"
    dispatch, flag = 0xc186b1, 0xc2165e
    emu.unwatch()
    for pc in ((dispatch, 0xc1befe, 0xc49d6a, 0xc47370, 0xc49dd6, 0xc49d1e, 0xc49d65)
               if ebb else (flag, 0xc216ac, 0xc1ff2a, dispatch, 0xc075dd, 0xc07613)):
        emu.watch(pc)

    def expect(pc, narrow=False):
        # A step may end at VBlank, including between flag clear and RTS.
        for _ in range(120):
            hit = emu.step(0)
            if not hit:
                continue
            r = emu.regs()
            if (hit.pc != pc or r["db"] != 126 or r["e"] or r["m8"] or r["x8"] != narrow):
                raise ValueError(f"{game}: expected ${pc:06X}, got {r}")
            return r
        raise ValueError(f"{game}: timeout waiting for ${pc:06X}")

    def word(addr, size=2):
        return int.from_bytes(emu.read(0x7e0000+addr, size), "little")

    def check_state():
        q = intro.queue
        if (word(0x5e02), word(0x5e04), word(0x5dc0), word(0x5d9a),
                emu.read(0x7e9c08, 59)) != (q.read, q.write, q.current, q.pending, bytes(intro.flags)):
            raise ValueError(f"{game}: queue or flag mismatch in phase {intro.phase}")

    if not lib.eb_intro_start(byref(intro)):
        raise ValueError("foreground rejected")
    if ebb:
        r = expect(dispatch, True)
        if (image[0x33febe:0x33fec3] != bytes.fromhex("08 d0 fe f3 00")
                or image[0x33fed0:0x33fed3] != bytes.fromhex("1f 41 02")
                or word(r["d"]+14, 4) != 0xf3fed0 or expect(0xc1befe)["a"] != 2
                or expect(0xc49d6a)["a"] != 1
                or (intro.phase, intro.caller, intro.resume) != (1, 0xf3fec3, 0xf3fed3)):
            raise ValueError("unexpected scene call")
        r = expect(0xc47370)
        if (r["a"], r["x"]) != (intro.bg_a, intro.bg_b):
            raise ValueError("scene background pair mismatch")
        r = expect(0xc49dd6)
        if (word(r["d"]+6, 4) != 0xf8ad64 or image[0x38ad64] != 9
                or not lib.eb_intro_loaded(byref(intro))):
            raise ValueError("unexpected scene command")
        for i in range(128):
            r = expect(0xc49d1e)
            if r["a"] != intro.scroll or not lib.eb_intro_scroll(byref(intro)):
                raise ValueError(f"scroll input mismatch at {i}")
            r = expect(0xc49d65)
            if word(r["d"]+14) != (i+1)*64 or word(0x3b) != intro.scroll_y:
                raise ValueError(f"scroll output mismatch at {i}")
        r = expect(0xc49dd6)
        if (word(r["d"]+6, 4), word(r["d"]+4), intro.phase) != (intro.scene_text, intro.scroll, 3):
            raise ValueError("scene text handoff mismatch")
    else:
        r = expect(flag)
        if (image[0x7de2b:0x7de2f] != bytes.fromhex("05 7f 01 02")
                or (r["a"], r["x"], intro.phase) != (383, 0, 4)):
            raise ValueError("foreground clear mismatch")
        expect(0xc216ac)
        expect(0xc1ff2a)
        check_state()
        r = expect(dispatch)
        if word(r["d"]+14, 4) != 0xc5ea35 or word(0x5d9a):
            raise ValueError("unexpected map script")
        expect(0xc075dd)
        if not lib.eb_intro_loaded(byref(intro)):
            raise ValueError("queued event rejected")
        expect(0xc07613)
        r = expect(dispatch)
        if word(r["d"]+14, 4) != intro.queue.scripts[0]:
            raise ValueError("wrong queued script")
        for index in (469, 11):
            r = expect(flag)
            if (r["a"], r["x"]) != (index, 1):
                raise ValueError("unexpected queued flag")
            expect(0xc216ac)
        if (intro.phase != 5 or intro.resume != 0xc5e711
                or image[0x5e711:0x5e715] != bytes.fromhex("1f eb ff 06")):
            raise ValueError("incorrect fade handoff")
    check_state()


def trace_intro(emu, game, lib, selected_speed, image):
    """From queue reset through the first foreground scene transition."""
    ebb = game == "ebbr"
    intro = Intro()
    if not lib.eb_intro_prepare(byref(intro), int(not ebb), selected_speed):
        raise ValueError("intro preparation rejected")
    q = intro.queue

    def word(addr, size=2):
        return int.from_bytes(emu.read(0x7e0000+addr, size), "little")

    position, start, lock, enqueue, queued = 0xc0b65f, 0xc46881, 0xc46594, 0xc064e3, 0xc1feb2
    flag, speed, script = 0xc2165e, 0xc1fec9, 0xc186b1
    path = [position, start, lock, enqueue, queued] + ([] if ebb else [flag, speed]) + [script]
    emu.unwatch()
    for pc in path:
        emu.watch(pc)
    for _ in range(60):
        hit = emu.step(0)
        if not hit:
            continue
        r = emu.regs()
        if hit.pc != path.pop(0) or r["db"] != 0x7e or r["m8"] or r["x8"] or r["e"]:
            raise ValueError(f"{game}: wrong intro entry {r}")
        if hit.pc == lock and (r["a"] != 255 or emu.read(0x7e98a3, 1) != b"\0"):
            raise ValueError(f"{game}: unexpected intro lock mode")
        if hit.pc == position and (r["a"], r["x"]) != (intro.x, intro.y):
            raise ValueError(f"{game}: wrong second position")
        if hit.pc == enqueue and r["a"] != 8:
            raise ValueError(f"{game}: wrong intro event")
        if hit.pc == flag and (r["a"], r["x"]) != (11, 1):
            raise ValueError(f"{game}: wrong intro flag")
        if hit.pc == script:
            if (word(0x5dea), word(0x5dec, 4), word(0x5e02), word(0x5e04),
                    word(0x5dc0), word(0x5d9a)) != (
                    q.kinds[0], q.scripts[0], q.read, q.write, q.current, q.pending):
                raise ValueError(f"{game}: initial event queue mismatch")
            if (word(0x9877), word(0x987b), word(0x987f), word(0x10e4),
                    word(0x9625), word(0x9627, 4), word(0x964b), word(0x4a66),
                    emu.read(0x7e9c08, 59), word(r["d"]+14, 4)) != (
                    intro.x, intro.y, intro.direction, intro.actor_flags, intro.text_index,
                    intro.text_rate, intro.text_delay, intro.intro_mode, bytes(intro.flags),
                    intro.foreground):
                raise ValueError(f"{game}: initial script state mismatch")
            trace_foreground(emu, game, image, lib, intro)
            return intro
    raise ValueError(f"{game}: intro script not reached")


def beginnings_handoff(emu, lib, intro):
    """Follow the default EBBR path only; compare the queue, not unrelated flags."""
    emu.watch(0xc49e58)
    for _ in range(4100):
        if emu.step(0):
            break
    else:
        raise ValueError("missing EBBR roll exit")
    r = emu.regs()
    if r["db"] != 126 or r["e"] or r["m8"] or r["x8"] or r["pbpc"] != 0xc49e58:
        raise ValueError(f"unexpected EBBR roll exit {r}")
    before = bytes(intro)
    if lib.eb_intro_loaded(byref(intro)) or bytes(intro) != before:
        raise ValueError("premature EBBR map dispatch")
    for _ in range(29):
        intro.phase = 2  # same line boundary as the native video loop
        for _ in range(128):
            if not lib.eb_intro_scroll(byref(intro)):
                raise ValueError("early end of EBBR scroll")
    if intro.scroll_y != 960 or intro.scroll or intro.phase != 3:
        raise ValueError("wrong EBBR roll exit state")
    emu.unwatch()
    for pc in (0xc075dd, 0xc07613, 0xc186b1):
        emu.watch(pc)
    start = emu.frame
    dispatches = [(106, 0xf3feea, True), (552, 0xf3ff75, True), (552, 0xf3ff0d, True),
                  (565, 0xf90ce9, False), (565, 0xf6b25d, True), (631, 0xc5ea35, False),
                  (705, 0xf3ffa6, False)]
    commits = 0
    # This naming/RNG trace confirms review at +220, not the visual
    # capture's +200. It reaches the dequeue one frame earlier. Keep
    # both schedules exact; do not search for a nearby matching frame.
    while emu.frame-start < 715:
        hit = emu.step(0)
        if not hit:
            continue
        r = emu.regs()
        t = emu.frame-start
        if r["db"] != 126 or r["e"] or r["m8"]:
            raise ValueError(f"unexpected EBBR map contract {r}")
        if hit.pc == 0xc186b1:
            script = int.from_bytes(emu.read(r["d"]+14, 4), "little")
            if not dispatches or dispatches.pop(0) != (t, script, r["x8"]):
                raise ValueError(f"unexpected EBBR script ${script:06X} at {t}")
            if not dispatches and (intro.resume != script or intro.phase != 5):
                raise ValueError("EBBR cold event did not resume")
            continue
        if r["x8"] or t != 705:
            raise ValueError(f"unexpected EBBR queue contract at {t}: {r}")
        if hit.pc == 0xc075dd:
            if (emu.read(0x7e5dea, 6) != bytes.fromhex("08 00 a6 ff f3 00")
                    or not lib.eb_intro_loaded(byref(intro))):
                raise ValueError("EBBR queue rejected")
        else:
            q = intro.queue
            for addr, value in ((0x5e02, q.read), (0x5e04, q.write),
                                (0x5dc0, q.current), (0x5d9a, q.pending)):
                if emu.read(0x7e0000+addr, 2) != value.to_bytes(2, "little"):
                    raise ValueError(f"wrong EBBR queue word ${addr:04X}")
            commits += 1
    if dispatches or commits != 1 or emu.read(0x7e9875, 8) != bytes.fromhex("00 00 8c 1f 00 00 69 0d"):
        raise ValueError("incomplete EBBR map transition")
    emu.unwatch()


def check_lamp(emu, lib, state, image):
    """Default EBBR path: verify the event handoff and each 16.16 lamp position."""
    from tools.port.beginnings_art import BEDROOM, LAMP, lamp_event

    class Lamp(Structure):
        _fields_ = [("position", c_uint32*2), ("tick", c_uint16),
                    ("center_x", c_uint16), ("center_y", c_uint16), ("rise", c_int16)]

    emu.unwatch()
    emu.load_state(state)
    for _, keys, _ in BEDROOM.steps():
        emu.step(keys)
    tables = {}
    lamp_event(image, tables)
    vectors = (c_uint16*112)(*tables["vectors"])
    slopes = (c_uint16*16)(*tables["slopes"])
    door = (c_uint16*2)(*tables["door"])
    ring = (c_uint8*4096).from_buffer_copy(emu.wram[0xe000:0xf000])
    hero = (c_uint32*2).from_buffer_copy(emu.wram[0x9875:0x987d])
    lamp = Lamp()
    lib.eb_lamp_start.restype = None
    lib.eb_lamp_start(byref(lamp))
    required = {0xc07526: 1, 0xc06aca: 1, 0xc186b1: 1, 0x8098a0: 48, 0x8098ae: 48,
                0xf86ec5: 120, 0xc41fff: 130, 0xc46adb: 10, 0xc47044: 10}
    for pc in (*required, 0xc41eff, 0x809fc8, 0xc4aa8e, 0xc0b0b8):
        emu.watch(pc)
    calls = Counter()
    # +220 review clock. The first two table fetches overlap the last
    # field frames. Source dispatches after the fade are not combat lifts.
    pointers = unpack_from("<23I", image, 0x20a040)
    sine = unpack_from("<256b", image, 0xb425)
    dispatches = [(31, 0xf6a880, False), (398, 0xf7f44f, False), (425, 0xef794b, True)]
    tail = ((i, 0, 0) for i in range(251, 426))
    for tick, buttons, pad in (*LAMP.steps(), *tail):
        if tick == 251:
            emu.unwatch()
            for pc in (0xc4aa8e, 0xc0b0b8, 0xc186b1, 0xc0af24, 0xc0af53):
                emu.watch(pc)
        if tick <= 30:
            moved = lib.eb_walk_to_door(hero, ring, lib.eb_walk_direction(pad), door)
            if (moved == 2) != (tick == 30):
                raise ValueError(f"EBBR lamp door timing at {tick}")
        while (hit := emu.step(buttons)):
            r = emu.regs()
            if (r["db"] != 126 or r["e"] or r["m8"] or r["pbpc"] != hit.pc
                    or (hit.pc != 0xc186b1 and r["x8"])):
                raise ValueError(f"unexpected EBBR encounter contract {r}")
            if hit.pc == 0xc186b1:
                script = int.from_bytes(emu.read(r["d"]+14, 4), "little")
                if not dispatches or dispatches.pop(0) != (tick, script, r["x8"]):
                    raise ValueError(f"wrong encounter script ${script:06X} at {tick}")
                if tick > 31:
                    continue
            if hit.pc == 0xc0af24:
                # Load primes one table in black, then two share the
                # first script field. X is the end offset in bytes,
                # DP+0/2 the phase step and starting angle.
                i = calls[hit.pc]
                expected_tick = 353 if not i else max(399, 397+i)
                if ((tick, r["a"], r["x"], calls[0xc0af53]) != (expected_tick, 2, 448, 224*i)
                        or unpack_from("<HH", emu.wram, r["d"]) != (0x400, (2+2*i) << 8)):
                    raise ValueError(f"wrong battle wave entry {i} at {tick}")
            if hit.pc == 0xc0af53:
                i, row = divmod(calls[hit.pc], 224)
                angle = (2+2*i+4*row) & 255
                if (r["x"], r["y"], r["a"]) != (angle, 2*row, (sine[angle]*0x2000 >> 16) & 65535):
                    raise ValueError(f"wrong vertical distortion at table {i}, line {row}")
            if hit.pc in (0xc4aa8e, 0xc0b0b8):
                i = calls[hit.pc]
                if i >= len(pointers) or tick != 247+2*i:
                    raise ValueError(f"wrong swirl mask timing {i} at {tick}")
                if hit.pc == 0xc4aa8e:
                    if r["x"] != 4*i or calls[0xc0b0b8] != i:
                        raise ValueError("wrong swirl pointer index")
                elif (calls[0xc4aa8e] != i+1 or r["a"] != 4-i%2
                      or emu.read(r["d"]+14, 4) != pointers[i].to_bytes(4, "little")):
                    raise ValueError("wrong swirl transfer channel or pointer")
            calls[hit.pc] += 1
            if hit.pc == 0xc07526 and (tick, r["a"], r["x"]) != (30, 996, 426):
                raise ValueError("wrong lamp door coordinates")
            if hit.pc == 0xc06aca and (tick, r["a"]) != (30, 0xe48):
                raise ValueError("wrong lamp door record")
        if tick >= 251:
            continue
        # As with the cold dequeue, this +220 review trace enters the
        # movement one tick before the separate +200 visual route.
        if tick >= 68:
            moving = lib.eb_lamp_step(byref(lamp), hero, vectors, slopes)
            if moving != (tick < 245):
                raise ValueError(f"wrong lamp contact timing at {tick}")
        def word(offset):
            return unpack_from("<H", emu.wram, offset)[0]
        expected = (word(0xb8e) << 16 | word(0xc42), word(0xbca) << 16 | word(0xc7e))
        if tuple(lamp.position) != expected or bytes(hero) != emu.read(0x7e9875, 8):
            raise ValueError(f"EBBR lamp/leader at {tick}: {tuple(lamp.position)} vs {expected}")
    if (any(calls[pc] != n for pc, n in required.items()) or not calls[0x809fc8]
            or not calls[0xc41eff] or lamp.tick != 177):
        raise ValueError(f"unexpected lamp movement calls: {calls}")
    if dispatches or calls[0xc0b0b8] != len(pointers) or calls[0xc4aa8e] != len(pointers):
        raise ValueError("incomplete swirl or missing battle script dispatch")
    if (calls[0xc0af24], calls[0xc0af53]) != (29, 29*224):
        raise ValueError("incomplete Haunted Lamp wave trace")
    emu.unwatch()
    print("ebbr: lamp door, 48 shake pairs, 120 orbit calls and ten pursuit steps matched")
    print("ebbr: 23 swirl pointer/channel pairs and both battle script entries verified")
    print("ebbr: 29 battle wave tables, 6496 signed vertical offsets verified")


def check_first_walk(emu, lib, game, intro, image):
    """Branch from each game's initial room, before the first walking input."""
    emu.unwatch()
    if game == "ebbr":
        beginnings_handoff(emu, lib, intro)
        slides = {2: 3, 6: 5}
    else:
        for _ in range(4100):
            emu.step(0)
            if emu.read(0x7e0031, 4) == bytes.fromhex("38 1f e2 03"):
                break
        else:
            raise ValueError("bedroom dismount not reached")
        slides = {0: 7, 2: 3}
    state = emu.save_state()
    axes = {0xc02d8f: (lib.eb_walk_x, 0xc03015), 0xc03017: (lib.eb_walk_y, 0xc0329d)}
    for entry, (fn, exit_pc) in axes.items():
        fn.argtypes = [c_uint32, c_uint16]
        fn.restype = c_uint32
        emu.watch(entry)
        emu.watch(exit_pc)
    count = 0
    for direction, keys in enumerate(("up", "up+right", "right", "down+right",
                                      "down", "down+left", "left", "up+left")):
        emu.load_state(state)
        expected = [direction]
        if direction in slides:
            expected.append(slides[direction])
        pending = None
        for _ in range(128):
            hit = emu.step(keys)
            if not hit:
                continue
            r = emu.regs()
            if hit.pc in axes:
                if (pending or r["db"] != 0x7e or r["m8"] or r["x8"] or r["e"]
                        or r["x"] & 12 or emu.read(0x7e9883, 2) != b"\0\0"):
                    raise ValueError(f"unexpected bedroom walk contract: {r}")
                if r["a"] != expected[0]:
                    raise ValueError(f"wrong candidate direction: {keys}, {r}")
                fn, exit_pc = axes[hit.pc]
                pos = int.from_bytes(emu.read(r["d"]+14, 4), "little")
                pending = (exit_pc, fn(pos, r["a"]))
            else:
                result = int.from_bytes(emu.read(r["d"]+26, 4), "little")
                if pending != (hit.pc, result):
                    raise ValueError(f"wrong walk coordinate: {keys}, {pending}, {result}")
                pending = None
                count += 1
                if hit.pc == 0xc0329d:
                    expected.pop(0)
                    if not expected:
                        break
        else:
            raise ValueError(f"walk timeout: {keys}")
    print(f"{game}: {count} dry-floor candidate coordinates matched across eight directions")
    check_walk_collision(emu, lib, state, game)
    if game == "ebbr":
        check_lamp(emu, lib, state, image)


def check_walk_collision(emu, lib, state, game):
    """Replay each held direction, including repeated contacts at walls."""
    emu.unwatch()
    for pc in (0xc0449b, 0xc0404f, 0xc05b7b, 0xc0460f, 0xc046fe):
        emu.watch(pc)
    collision = lib.eb_walk_collision
    collision.argtypes = [POINTER(c_uint8), c_uint16, c_uint16, POINTER(c_uint16)]
    collision.restype = c_uint16
    calls = blocked = slides = accepted = 0
    pads = (0x40, 0x50, 0x10, 0x90, 0x80, 0xa0, 0x20, 0x60)
    directions = ("up", "up+right", "right", "down+right", "down", "down+left", "left", "up+left")
    for keys, pad in zip(directions, pads):
        emu.load_state(state)
        pos = (c_uint32*2).from_buffer_copy(emu.wram[0x9875:0x987d])
        direction_input = lib.eb_walk_direction(pad)
        pending = None
        committing = False
        frames = 0
        while frames < 96 or pending or committing:
            hit = emu.step(keys)
            if not hit:
                frames += 1
                if frames > 100:
                    raise ValueError("map collision did not return")
                continue
            r = emu.regs()
            if r["db"] != 0x7e or r["m8"] or r["x8"] or r["e"]:
                raise ValueError(f"wrong walk contract: {r}")
            if hit.pc in (0xc0449b, 0xc0404f):
                continue
            if hit.pc == 0xc046fe:
                if (not committing or emu.read(0x7e28cc, 2) != b"\xff\xff"
                        or emu.read(0x7e9875, 8) != bytes(pos)
                        or emu.read(0x7e9885, 2) != moved.to_bytes(2, "little")):
                    raise ValueError(f"wrong committed walk position: {keys} frame {frames}")
                committing = False
                accepted += moved
            elif hit.pc == 0xc05b7b:
                requested = int.from_bytes(emu.read(r["d"]+14, 2), "little")
                if pending or committing or requested != direction_input:
                    raise ValueError(f"wrong walking input: {keys} frame {frames}")
                direction = c_uint16(requested)
                ring = (c_uint8*4096).from_buffer_copy(emu.wram[0xe000:0xf000])
                moved = lib.eb_walk_step(pos, ring, direction_input)
                committing = True
                flags = collision(ring, r["a"], r["x"], byref(direction))
                pending = flags, direction.value
                xy = r["a"], r["x"]
            else:
                actual = r["a"], int.from_bytes(emu.read(0x7e5da6, 2), "little")
                if pending != actual:
                    raise ValueError(f"collision {keys} {xy}: native {pending}, source {actual}")
                calls += 1
                blocked += bool(flags & 0xc0)
                slides += direction.value != requested
                pending = None
    if not blocked or not slides or blocked+slides >= calls or accepted != calls-blocked:
        raise ValueError("missing bedroom contact cases")
    print(f"{game}: {calls} map decisions matched ({accepted} moved, {blocked} blocked, {slides} redirected)")


def check_names(game, image, presses, speed=2):
    """First A wakes the editor; zero manual presses uses Don't Care."""
    ebb = game == "ebbr"
    party = 0xb680 if ebb else 0xb630
    fields = [(i, party+7*i, 6, 5 if ebb else 6) for i in range(4)]
    fields += ([(5, 0x981f, 10, 8)] if ebb else
               [(4, 0x9819, 6, 6), (5, 0x981f, 6, 6), (6, 0x9829, 6, 6)])
    emu = Emulator(str(ROOT / "build/collection" / game / "rebuilt.sfc"), render=False)
    try:
        keys = {900: "a", 970: "a", 1040: "a", 1110: "a"}
        if speed != 2:
            keys[940] = "up" if speed == 1 else "down"
        page, edit, result, review = 0xc1ec04, 0xc1e57f, 0xc1ec80, 0xc1fac0
        accept, member, world, position, ready = 0xc1fcd0, 0xc1fd0e, 0xc1fdf6, 0xc0b65f, 0xc064d4
        stats, experience = 0xc1d8d0, 0xc1d9e9
        level, growth, bounded, random = 0xc1d109, 0xc1d08b, 0xc45f7b, 0xc08e9a
        helpers = {level, growth, bounded, random}
        seen = set()
        levels = []
        sequence = [review, accept] + [member, stats]*4 + [experience, world, position, ready]
        lib = CDLL(str(ROOT / "build/eb-reset-test.so"))
        lib.eb_game_seed.restype = None
        seed = GameSeed()
        lib.eb_game_seed(byref(seed), image[0x15f5f5:0x15f645])
        number = 0
        for pc in {page, edit, result, *sequence, *helpers}:
            emu.watch(pc)
        expected = [page, edit, result]*len(fields) + sequence
        for _ in range(7000):
            hit = emu.step("start" if emu.frame < 790 and emu.frame % 30 < 4 else keys.get(emu.frame, 0))
            if not hit:
                continue
            r = emu.regs()
            if emu.frame < 1110:
                continue
            if hit.pc in helpers:
                if number != 4:
                    continue
                if r["db"] != 0x7e or r["m8"] or r["x8"] or r["e"]:
                    raise ValueError(f"{game}: unexpected growth entry {r}")
                seen.add(hit.pc)
                if hit.pc == level:
                    if (r["a"], r["x"]) != (4, 0):
                        raise ValueError(f"{game}: unexpected level-up arguments {r}")
                    levels.append((emu.read(0x7e0024, 4), emu.read(0x7e99ce+285, 35)))
                continue
            if (r["pbpc"] != expected.pop(0) or r["db"] != 0x7e or r["m8"] or r["x8"] or r["e"]):
                raise ValueError(f"{game}: unexpected naming entry {r}")
            if hit.pc == review:
                keys = {emu.frame+220: "a"}
                snapshot = bytes(emu.sram[:8192])
                continue
            if hit.pc == stats:
                number += 1
                if (r["a"], r["x"], r["y"]) != (number, seed.party[number-1].level, 0):
                    raise ValueError(f"{game}: wrong member seed {r}")
                continue
            if hit.pc == experience:
                if seen != helpers or len(levels) != seed.party[3].level-1:
                    raise ValueError(f"{game}: incomplete level progression")
                levels.append((emu.read(0x7e0024, 4), emu.read(0x7e99ce+285, 35)))
                number = 0
                native = check_growth(lib, game, image, seed, levels)
                replay_new_game(lib, game, image, presses, native, speed)
                amount = int.from_bytes(emu.read(r["d"]+14, 4), "little")
                if (r["a"], r["x"], amount) != (4, 0, seed.party[3].experience):
                    raise ValueError(f"{game}: wrong experience seed {r} {amount}")
                continue
            if hit.pc in (accept, member, world, position):
                if hit.pc == accept and r["a"] != 1:
                    raise ValueError(f"{game}: unexpected review selection")
                if hit.pc == position and (r["a"], r["x"]) != (seed.x, seed.y):
                    raise ValueError(f"{game}: wrong position arguments")
                continue
            if hit.pc == ready:
                if snapshot != bytes(emu.sram[:8192]):
                    raise ValueError(f"{game}: premature new-game save")
                xy = seed.x.to_bytes(2, "little") + seed.y.to_bytes(2, "little")
                if (emu.read(0x7e9d1f, 4) != xy or
                        emu.read(0x7e9831, 4) != seed.cash.to_bytes(4, "little")):
                    raise ValueError(f"{game}: wrong initial position or cash")
                for i, member_seed in enumerate(seed.party):
                    base = 0x7e99d8 + i*95
                    m = native.members[i]
                    if (emu.read(base-5, 9) != bytes([m.level])+bytes(m)[:8]
                            or emu.read(base+11, 14) != bytes(m.stats)*2
                            or emu.read(base+59, 4) != m.hp.to_bytes(2, "little")*2
                            or emu.read(base+65, 4) != m.pp.to_bytes(2, "little")*2):
                        raise ValueError(f"{game}: member {i} stats or experience")
                    if (emu.read(base+25, 14) != bytes(member_seed.items)
                            or emu.read(base+69, 2) != member_seed.scale.to_bytes(2, "little")):
                        raise ValueError(f"{game}: member {i} initial state")
                intro = trace_intro(emu, game, lib, speed, image)
                if not presses:
                    check_first_walk(emu, lib, game, intro, image)
                print(f"{game}: speed {speed}, {presses} A/field, {len(levels)} levels, RNG, party and "
                      f"intro ${intro.foreground:06X} verified")
                return
            index, dest, width, length = fields[0]
            if hit.pc == page:
                args = (width, dest, index)
                keys.update({emu.frame+140+i*30: "a" for i in range(presses+1)})
                if not presses:
                    keys.update({emu.frame+240: "up", emu.frame+300: "a"})
                keys[emu.frame+520] = "start"
            elif hit.pc == edit:
                args = (0x1a, width, dest)
            else:
                name = (b"q"*min(presses, length)).ljust(width, b"\0")
                if not presses:
                    from tools.port.menu_art import suggestions
                    name = bytes(suggestions(game, image)[index*70:index*70+width])
                if r["a"] or emu.read(0x7e0000+dest, width) != name:
                    raise ValueError(f"{game}: unexpected name {index}")
                fields.pop(0)
                continue
            if (r["a"], r["x"], r["y"]) != args:
                raise ValueError(f"{game}: wrong naming parameters {r}")
        raise ValueError(f"{game}: naming trace incomplete")
    finally:
        emu.close()


if __name__ == "__main__":
    for game, image in verified_images():
        check(game, image)
        check_setup(game, image, False)
        check_setup(game, image, True)
        check_names(game, image, 11)
        check_names(game, image, 0)
        for speed in (1, 2, 3):
            check_names(game, image, 1, speed)
