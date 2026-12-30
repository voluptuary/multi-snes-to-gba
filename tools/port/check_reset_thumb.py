"""Execute the freestanding Thumb reset HAL on the host, never on real saves."""
from ctypes import CDLL, POINTER, byref, sizeof
from functools import reduce
from operator import xor
from struct import iter_unpack, pack
from subprocess import check_output

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)

from tools.port.check_reset_state import State, SpriteLists
from tools.port.check_file_menu import GameSeed, Party, Intro, Queue
from tools.port.menu_probe import growth_data
from tools.port.reset_contracts import ROOT, verified_images

ROM, RAM, SAVE = 0x08000000, 0x02000000, 0x0e000000
STOP = ROM + 0xfff0


def test_record(size, seed):
    payload = bytes((i * 37 + seed) & 255 for i in range(size - 32))
    parity = reduce(xor, (w for w, in iter_unpack("<H", payload)))
    return bytes([seed]) * 28 + pack("<HH", sum(payload) & 65535, parity) + payload


def check_repair(cpu, call, game, size):
    prefix = bytes(range(1, 21))
    prefix_addr = RAM + 0xc00
    cpu.mem_write(prefix_addr, prefix)
    records = [(prefix + test_record(size, seed)[20:]).ljust(0x550, b"\xcc")
               for seed in (13, 27)]
    blank = (prefix + bytes(size-20)).ljust(0x550, b"\xcc")
    for bad in range(4):
        pair = bytearray(b"".join(records))
        for copy in range(2):
            if bad & (1 << copy):
                pair[copy*0x550 + size-1] ^= 1
        cpu.mem_write(RAM, bytes(pair))
        result = call("eb_slot_repair", RAM, game, prefix_addr)
        expected = [records, [records[1]]*2, [records[0]]*2, [blank]*2][bad]
        if result != (7 if bad == 3 else bad) or cpu.mem_read(RAM, len(pair)) != b"".join(expected):
            raise ValueError(f"{game}: incorrect recovery for damage mask {bad}")
    pair = bytearray(b"".join(records))
    pair[19] = 0
    cpu.mem_write(RAM, bytes(pair))
    if call("eb_slot_repair", RAM, game, prefix_addr) != 1 or cpu.mem_read(RAM, len(pair)) != blank + records[1]:
        raise ValueError("header mismatch was not blanked independently")
    cpu.mem_write(prefix_addr, bytes(20))
    if call("eb_slot_repair", RAM, game, prefix_addr) != 8:
        raise ValueError("invalid prefix accepted")


def main():
    build = ROOT / "build"
    nm = check_output(["arm-none-eabi-nm", build / "eb-reset.elf"], text=True)
    funcs = {name: int(addr, 16) for addr, kind, name in
             (line.split() for line in nm.splitlines()) if kind == "T"}
    writes = []

    def boot():
        machine = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        machine.mem_map(ROM, 65536)
        machine.mem_write(ROM, (build / "eb-reset.bin").read_bytes())
        machine.mem_map(RAM, 8192)
        machine.mem_map(SAVE, 32768)
        machine.hook_add(UC_HOOK_MEM_WRITE, lambda uc, access, addr, size, value, data:
                         writes.append((addr, size, value)), begin=SAVE, end=SAVE+32767)
        return machine

    cpu = boot()

    def call(name, *args):
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            cpu.reg_write(reg, value)
        cpu.reg_write(UC_ARM_REG_SP, RAM + 8192)
        cpu.reg_write(UC_ARM_REG_LR, STOP | 1)
        cpu.emu_start(funcs[name] | 1, STOP, count=1000000)
        if cpu.reg_read(UC_ARM_REG_PC) != STOP:
            raise RuntimeError(f"{name} did not return")
        return cpu.reg_read(UC_ARM_REG_R0)

    # $C0:75DD eb_queue_take in isolation on compiled Thumb: native status,
    # the full 32-byte queue plus canaries either side, and no SRAM traffic.
    canary_before = b"\x10\x21\x32\x43\x54\x65\x76\x87"
    canary_after = b"\x98\xa9\xba\xcb\xdc\xed\xfe\x0f"
    region_addr = RAM + 0x800
    queue_addr = region_addr + len(canary_before)
    kinds = (0x0101, 0x2020, 0x4040, 0x8080)
    scripts = (0x00c5e70b, 0x01d5e70c, 0x7e123456, 0x80fffedc)
    assert sizeof(Queue) == 32

    def seed_queue(read, write, pending, current=0x1234):
        q = Queue()
        for i in range(4):
            q.kinds[i] = kinds[i]
            q.scripts[i] = scripts[i]
        q.read, q.write, q.current, q.pending = read, write, current, pending
        region = canary_before + bytes(q) + canary_after
        cpu.mem_write(region_addr, region)
        return q, region

    def expected_take(q):
        out = Queue()
        for i in range(4):
            out.kinds[i] = q.kinds[i]
            out.scripts[i] = q.scripts[i]
        out.read = (q.read + 1) & 3
        out.write = q.write
        out.current = q.kinds[q.read]
        out.pending = 0
        return out

    def take_case(q, kind, script, expected):
        region = canary_before + bytes(q) + canary_after
        cpu.mem_write(region_addr, region)
        result = call("eb_queue_take", queue_addr, kind, script)
        actual = bytes(cpu.mem_read(region_addr, len(region)))
        wanted = region if expected is None else canary_before + bytes(expected) + canary_after
        if result != (0 if expected is None else 1) or actual != wanted:
            raise ValueError("Thumb eb_queue_take mismatch")

    writes.clear()
    taken = rejected = 0
    for read in range(4):
        for pending in (0, 1):
            q, _ = seed_queue(read, (read + 1) & 3, pending)
            expected = expected_take(q)
            if read == 3 and expected.read != 0:
                raise ValueError("slot 3 wrap setup failed")
            take_case(q, kinds[read], scripts[read], expected)
            taken += 1

    # Out-of-range reads: 4 and $FFFF, with distinct and equal write.
    for bad_read in (4, 0xffff):
        for write in (1, bad_read):
            q, _ = seed_queue(bad_read, write, 1)
            take_case(q, 8, 0x00c5e70b, None)
            rejected += 1

    # Null pointer, with a valid queue region left as an untouched witness.
    q, region = seed_queue(0, 1, 1)
    for kind, script in ((8, 0x00c5e70b), (0, 0)):
        if call("eb_queue_take", 0, kind, script) != 0 or bytes(
                cpu.mem_read(region_addr, len(region))) != region:
            raise ValueError("null queue accepted or mutated memory")
        rejected += 1

    # Empty ring at each read position, even with matching kind and script.
    for read in range(4):
        q, _ = seed_queue(read, read, 1)
        take_case(q, kinds[read], scripts[read], None)
        rejected += 1

    # Wrong kind at each read position.
    for read in range(4):
        q, _ = seed_queue(read, (read + 1) & 3, 1)
        take_case(q, kinds[read] ^ 1, scripts[read], None)
        rejected += 1

    # Full 32-bit script mismatch: each byte independently, plus the
    # explicit cold $C5:E70B -> $C6:E70B bank-only change at slot 0.
    for read in range(4):
        q, _ = seed_queue(read, (read + 1) & 3, 1)
        for delta in (0x00000001, 0x0000e700, 0x005a0000, 0xa5000000):
            take_case(q, kinds[read], scripts[read] ^ delta, None)
            rejected += 1
    q, _ = seed_queue(0, 1, 1)
    take_case(q, kinds[0], 0x00c6e70b, None)
    rejected += 1

    # A rejection must leave the ring usable without reseeding it.
    q, region = seed_queue(2, 3, 1, current=0x2222)
    if call("eb_queue_take", queue_addr, kinds[2] ^ 1, scripts[2]) != 0:
        raise ValueError("wrong kind accepted before recovery")
    rejected += 1
    if bytes(cpu.mem_read(region_addr, len(region))) != region:
        raise ValueError("rejection mutated queue before recovery")
    if call("eb_queue_take", queue_addr, kinds[2], scripts[2]) != 1:
        raise ValueError("valid dequeue after rejection failed")
    taken += 1
    expected = expected_take(q)
    if bytes(cpu.mem_read(region_addr, len(region))) != (
            canary_before + bytes(expected) + canary_after):
        raise ValueError("post-rejection dequeue corrupted queue/canaries")
    if writes:
        raise ValueError("eb_queue_take matrix wrote to SRAM")
    print(f"Thumb: eb_queue_take {taken} success and {rejected} rejection cases passed")

    # EBGSB normal walking, including both low-word and 32-bit wrap.
    dx = (0, 63718, 90112, 63718, 0, -63718, -90112, -63718)
    dy = (-90112, -63718, 0, 63718, 90112, 63718, 0, -63718)
    for pos in (0, 0x1fb89fe0, 0x04528000, 0xffffffff):
        for direction in range(8):
            for fn, steps in (("eb_walk_x", dx), ("eb_walk_y", dy)):
                if call(fn, pos, direction) != (pos+steps[direction]) & 0xffffffff:
                    raise ValueError(f"{fn}: wrong step {direction} from {pos:#x}")
    print("Thumb: EBGSB 64 normal walk axis and wrap checks passed")

    # Every D-pad combination, both alone and with all non-direction
    # buttons held. Idle and opposing directions must not move the leader.
    directions = (0x40, 0x50, 0x10, 0x90, 0x80, 0xa0, 0x20, 0x60)
    for pad in range(0, 256, 16):
        expected_dir = directions.index(pad) if pad in directions else 0xffff
        for extra in (0, 0x30f):
            if call("eb_walk_direction", pad | extra) != expected_dir:
                raise ValueError(f"Thumb: wrong direction for keys {pad | extra:#x}")

    # The west door is found by the four-pixel lookahead, the east
    # return by direct contact. A ring alias is not the same world door.
    ring, door = RAM + 256, RAM + 16
    for x, y, direction, tx, ty in ((7988, 1106, 6, 996, 138), (7656, 1000, 2, 958, 125)):
        cells = bytearray(4096)
        cells[(ty & 63)*64 + (tx & 63)] = 0x90
        cpu.mem_write(ring, bytes(cells))
        origin = pack("<HHHH", 0x9fe0, x, 0x8000, y)
        cpu.mem_write(RAM, origin)
        cpu.mem_write(door, pack("<HH", tx, ty))
        if call("eb_walk_to_door", RAM, ring, direction, door) != 2 or cpu.mem_read(RAM, 8) != origin:
            raise ValueError("Thumb: missed door or committed a step during transition")
        cpu.mem_write(door, pack("<HH", tx-64, ty))
        if call("eb_walk_to_door", RAM, ring, direction, door) == 2:
            raise ValueError("Thumb: wrapped collision tile triggered an unrelated door")
    print("Thumb: 32 D-pad combinations and both upstairs door contacts/aliases passed")

    state, sprites = State(), SpriteLists()
    host = CDLL(str(build / "eb-reset-test.so"))
    host.eb_reset_prepare.argtypes = [POINTER(State), POINTER(SpriteLists)]
    host.eb_reset_prepare.restype = None
    host.eb_reset_prepare(state, sprites)
    call("eb_reset_prepare", RAM, RAM + 64)
    if (cpu.mem_read(RAM, sizeof(state)) != bytes(state) or
            cpu.mem_read(RAM + 64, sizeof(sprites)) != bytes(sprites)):
        raise ValueError("Thumb and host cold states differ")

    expected = bytearray(b"\xa5" * 32768)
    sizes = []
    for game, image in verified_images():
        choice = {"ebbr": 0, "ebgsb": 1}[game]
        seed = GameSeed()
        rows = image[0x15f5f5:0x15f645]
        growth = growth_data(image)
        host.eb_game_seed.restype = None
        host.eb_game_seed(byref(seed), rows)
        cpu.mem_write(RAM+256, rows+growth)
        call("eb_game_seed", RAM, RAM+256)
        if cpu.mem_read(RAM, sizeof(seed)) != bytes(seed):
            raise ValueError(f"{game}: Thumb party seed mismatch")
        for rng in (0x56781234, 0x00000000, 0xffffffff):
            party = Party(rng & 65535, rng >> 16)
            cpu.mem_write(RAM+128, bytes(party))
            if (not host.eb_party_init(byref(party), byref(seed), growth, choice)
                    or not call("eb_party_init", RAM+128, RAM, RAM+336, choice)
                    or cpu.mem_read(RAM+128, sizeof(party)) != bytes(party)):
                raise ValueError(f"{game}: Thumb growth mismatch for {rng:x}")
        print(f"{game}: Thumb party initialization matched three RNG states")
        for speed in (1, 2, 3):
            intro = Intro()
            cpu.mem_write(RAM, bytes(intro))
            if (not host.eb_intro_prepare(byref(intro), choice, speed)
                    or not call("eb_intro_prepare", RAM, choice, speed)
                    or cpu.mem_read(RAM, sizeof(intro)) != bytes(intro)):
                raise ValueError(f"{game}: Thumb intro mismatch at speed {speed}")
            # Dirty the flag byte to distinguish clearing bit 6 from a no-op.
            intro.flags[47] = 255
            cpu.mem_write(RAM, bytes(intro))
            if (call("eb_intro_loaded", RAM) or not host.eb_intro_start(byref(intro))
                    or not call("eb_intro_start", RAM) or call("eb_intro_start", RAM)
                    or intro.flags[47] != (191 if choice else 255)
                    or cpu.mem_read(RAM, sizeof(intro)) != bytes(intro)):
                raise ValueError(f"{game}: Thumb foreground transition mismatch")
            if choice:
                # Unsupported branch must not consume the queue. Also exercise
                # read-index wrap on the verified cold-map branch.
                intro.flags[2] = 2
                cpu.mem_write(RAM, bytes(intro))
                if call("eb_intro_loaded", RAM) or cpu.mem_read(RAM, sizeof(intro)) != bytes(intro):
                    raise ValueError("alternate map branch consumed event")
                intro.flags[2] = 0
                intro.queue.read, intro.queue.write = 3, 0
                intro.queue.kinds[3], intro.queue.scripts[3] = 8, 0xc5e70b
                cpu.mem_write(RAM, bytes(intro))
            if (not host.eb_intro_loaded(byref(intro)) or not call("eb_intro_loaded", RAM)
                    or call("eb_intro_loaded", RAM) or (choice and intro.queue.read)
                    or cpu.mem_read(RAM, sizeof(intro)) != bytes(intro)):
                raise ValueError(f"{game}: Thumb load barrier mismatch")
            for i in range(0 if choice else 128):
                if (not host.eb_intro_scroll(byref(intro)) or not call("eb_intro_scroll", RAM)
                        or cpu.mem_read(RAM, sizeof(intro)) != bytes(intro)):
                    raise ValueError(f"Thumb scroll mismatch at tick {i}")
            if call("eb_intro_scroll", RAM) or cpu.mem_read(RAM, sizeof(intro)) != bytes(intro):
                raise ValueError("scroll escaped scene boundary")
        print(f"{game}: Thumb foreground and post-load transitions matched at all speeds")
        # Restore the original pending queue for the independent enqueue test.
        host.eb_intro_prepare(byref(intro), choice, 3)
        cpu.mem_write(RAM, bytes(intro))
        call("eb_queue_event", RAM, 0xffff, 123)
        if cpu.mem_read(RAM, sizeof(intro)) != bytes(intro):
            raise ValueError("current event was not suppressed")
        for kind in range(1, 5):
            call("eb_queue_event", RAM, kind, 100+kind)
        q = Intro.from_buffer_copy(cpu.mem_read(RAM, sizeof(intro))).queue
        if (q.write != 1 or list(q.kinds) != [4, 1, 2, 3] or
                list(q.scripts) != [104, 101, 102, 103]):
            raise ValueError("event ring did not wrap")
        base = SAVE + choice * 8192
        cpu.mem_write(SAVE, b"\xff" * 32768)
        writes.clear()
        if call("eb_save_begin", SAVE, choice) != base or writes != [
                (base+i, 1, 0) for i in reversed(range(8192))]:
            raise ValueError(f"{game}: incorrect Thumb save clear")
        cpu.mem_write(base + 8190, image[0x2f0ba7:0x2f0ba9])
        writes.clear()
        call("eb_save_begin", SAVE, choice)
        stride = int.from_bytes(image[0x2f063e:0x2f0640], "little")
        sizes.append(stride)
        check_repair(cpu, call, choice, stride)
        expected[base-SAVE+8190:base-SAVE+8192] = image[0x2f0ba7:0x2f0ba9]
        for i in range(6):
            if call("eb_save_record", SAVE, choice, i) != base + i * stride:
                raise ValueError(f"{game}: incorrect Thumb record address")
        if writes:
            raise ValueError(f"{game}: valid partition modified")
        print(f"{game}: Thumb cold state, SRAM byte writes and record addresses passed")

    # Six distinct logical slots, two distinct records apiece. Compare
    # the entire SRAM after each write, including padding and both markers.
    cpu.mem_write(SAVE, bytes(expected))
    slots = {}
    for game, size in enumerate(sizes):
        for slot in range(3):
            pair = [test_record(size, 1 + game*6 + slot*2 + c) for c in range(2)]
            slots[game, slot] = b"".join(record.ljust(0x550, b"\0") for record in pair)
            cpu.mem_write(RAM, slots[game, slot])
            start = game * 8192 + 2 * slot * size
            expected[start:start+2*size] = b"".join(pair)
            writes.clear()
            if not call("eb_slot_store", SAVE, game, slot, RAM):
                raise ValueError("valid slot rejected")
            if cpu.mem_read(SAVE, 32768) != expected or any(
                    width != 1 or not SAVE+start <= addr < SAVE+start+2*size
                    for addr, width, _ in writes):
                raise ValueError(f"slot isolation failed: {game}/{slot}")
    writes.clear()
    for (game, slot), pair in slots.items():
        for copy in range(2):
            for offset in (0x1c, 0x1f, 0x20, sizes[game]-1):
                damaged = bytearray(pair)
                damaged[copy*0x550 + offset] ^= 1
                cpu.mem_write(RAM, bytes(damaged))
                if call("eb_slot_payload_mask", RAM, game) != (3 ^ (1 << copy)):
                    raise ValueError("wrong damaged copy identified")
                if call("eb_slot_store", SAVE, game, slot, RAM):
                    raise ValueError("damaged payload accepted")
    cpu.mem_write(RAM, slots[0, 0])
    for game, slot in ((2, 0), (0, 3), (1, 0xffffffff)):
        if call("eb_slot_store", SAVE, game, slot, RAM):
            raise ValueError("invalid slot accepted")
    # Restart with only SRAM retained, then change a populated slot and
    # restart again. Never re-seed expected bytes into the new machine.
    for cycle in range(2):
        retained = bytes(cpu.mem_read(SAVE, 32768))
        cpu = boot()
        cpu.mem_write(SAVE, retained)
        for game in range(2):
            call("eb_save_begin", SAVE, game)
        for (game, slot), pair in slots.items():
            cpu.mem_write(RAM, b"\xff" * len(pair))
            if not call("eb_slot_load", SAVE, game, slot, RAM) or cpu.mem_read(RAM, len(pair)) != pair:
                raise ValueError(f"slot round trip failed: {game}/{slot}")
        if writes:
            raise ValueError("invalid store, restart or slot load wrote to SRAM")
        if cycle == 0:
            slots[0, 1] = test_record(sizes[0], 0x37) * 2
            cpu.mem_write(RAM, slots[0, 1])
            if not call("eb_slot_store", SAVE, 0, 1, RAM):
                raise ValueError("overwrite rejected")
            writes.clear()
    cpu.mem_write(SAVE+8190, b"\0\0")
    if call("eb_slot_store", SAVE, 0, 0, RAM) or call("eb_slot_load", SAVE, 0, 0, RAM):
        raise ValueError("unformatted slot accepted")
    if writes:
        raise ValueError("unformatted slot access modified SRAM")
    print("Thumb: six slot pairs survived two synthetic restarts and one overwrite")

    prefix = bytes(range(1, 21))
    cpu.mem_write(RAM+0xc00, prefix)
    for game, size in enumerate(sizes):
        start = game * 8192
        fixture = bytearray(b"\xff" * 32768)
        cpu.mem_write(SAVE, bytes(fixture))
        writes.clear()
        if call("eb_save_startup", SAVE, game, RAM+0xc00, RAM):
            raise ValueError("blank startup reported losses")
        blank = prefix + bytes(size-20)
        fixture[start:start+8192] = (blank*6).ljust(8190, b"\0") + expected[start+8190:start+8192]
        if cpu.mem_read(SAVE, 32768) != fixture or [w[0] for w in writes[-2:]] != [
                SAVE+start+8190, SAVE+start+8191]:
            raise ValueError("partition format or marker order failed")
        writes.clear()
        if call("eb_save_startup", SAVE, game, RAM+0xc00, RAM) or writes:
            raise ValueError("clean startup rewrote SRAM")
        good = prefix + test_record(size, 42)[20:]
        bad = good[:-1] + bytes([good[-1] ^ 1])
        cpu.mem_write(SAVE+start, bad + good + bad + bad + good + bad)
        if call("eb_save_startup", SAVE, game, RAM+0xc00, RAM) != 2:
            raise ValueError("wrong lost-slot bitmap")
        fixture[start:start+6*size] = good*2 + blank*2 + good*2
        if cpu.mem_read(SAVE, 32768) != fixture:
            raise ValueError("startup recovery crossed a slot or partition boundary")
        writes.clear()
        for src, dst in ((0, 0), (0, 2), (1, 0), (3, 1), (0, 3)):
            if call("eb_slot_copy", SAVE, game, src, dst):
                raise ValueError("invalid copy accepted")
        if call("eb_slot_erase", SAVE, game, 3, RAM+0xc00) or writes:
            raise ValueError("invalid file action modified SRAM")
        if not call("eb_slot_copy", SAVE, game, 2, 1):
            raise ValueError("could not copy file 3 to file 2")
        fixture[start+2*size:start+4*size] = good*2
        if cpu.mem_read(SAVE, 32768) != fixture:
            raise ValueError("wrong copy destination")
        if not call("eb_slot_erase", SAVE, game, 2, RAM+0xc00):
            raise ValueError("could not erase file 3")
        fixture[start+4*size:start+6*size] = blank*2
        if cpu.mem_read(SAVE, 32768) != fixture or any(
                width != 1 or not SAVE+start+2*size <= addr < SAVE+start+6*size
                for addr, width, _ in writes):
            raise ValueError("file action crossed a slot boundary")
        retained = bytes(cpu.mem_read(SAVE, 32768))
        cpu = boot()
        cpu.mem_write(SAVE, retained)
        cpu.mem_write(RAM+0xc00, prefix)
        writes.clear()
        if call("eb_save_startup", SAVE, game, RAM+0xc00, RAM) or writes:
            raise ValueError("post-action startup needed repairs")
        for slot in range(3):
            if not call("eb_file_row", SAVE, game, slot, RAM):
                raise ValueError("missing menu row after restart")
            if cpu.mem_read(RAM+2, 1)[0] != (slot != 2):
                raise ValueError("wrong menu occupancy after restart")
        menu = RAM + 0x1000
        if call("eb_menu_open", menu, SAVE, game, RAM+0xc00):
            raise ValueError("file menu failed to open")

        def choose(option, result=0):
            if call("eb_menu_choose", menu, option) != result:
                raise ValueError(f"unexpected menu result for {option}")

        # Empty slot 3, occupied slot 1, Continue and Setup handoffs.
        choose(3, 1)
        choose(1)
        choose(1, 2)
        choose(4, 3)
        choose(3)
        choose(0)  # No
        choose(2)
        choose(2, 4)  # slot 2 already occupied
        choose(0)  # cancel target
        if writes:
            raise ValueError("cancelled menu action wrote to SRAM")
        choose(2)
        choose(3)
        fixture[start+4*size:start+6*size] = good*2
        if cpu.mem_read(SAVE, 32768) != fixture:
            raise ValueError("menu copy failed")
        choose(1)
        choose(2, 4)  # no destinations
        choose(3)
        choose(1)  # Yes
        fixture[start:start+2*size] = blank*2
        if cpu.mem_read(SAVE, 32768) != fixture:
            raise ValueError("menu erase failed")
        choose(1, 1)
        # Replay the patch menu trace from occupancy 1,0,1. Holding
        # each key across a screen change must not confirm twice.
        fixture[start:start+6*size] = good*2 + blank*2 + good*2
        cpu.mem_write(SAVE, bytes(fixture))
        if call("eb_menu_open", menu, SAVE, game, RAM+0xc00):
            raise ValueError("input test failed to open")

        def press(key):
            for held in (key, key, key, 0):
                if call("eb_menu_keys", menu, held):
                    raise ValueError("unexpected input handoff")

        a, b, right, down = 1, 2, 16, 128
        writes.clear()
        for key in (a, right, a, a):
            press(key)
        fixture[start+2*size:start+4*size] = good*2
        if cpu.mem_read(SAVE, 32768) != fixture:
            raise ValueError("button-driven copy mismatch")
        writes.clear()
        for key in (a, right, a, down, b):
            press(key)
        if writes:
            raise ValueError("back button confirmed erase")
        for key in (right, a, down, a):
            press(key)
        fixture[start:start+2*size] = blank*2
        if cpu.mem_read(SAVE, 32768) != fixture:
            raise ValueError("button-driven delete mismatch")
    print("Thumb: button-driven file actions and held-key suppression passed")
    print("Thumb: menu handoffs, cancellation, copy and confirmed erase passed")
    print("Thumb: guarded copy, erase and restarted menu occupancy passed")
    print("Thumb: both formats, clean restarts and mixed three-slot recovery passed")


if __name__ == "__main__":
    main()
