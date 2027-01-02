"""AOT probe lowering for callers with bounded, contiguous field windows.

No opcode dispatch or address-space image at run time. Each memory site
is lowered to a fixed slot or a checked offset into a declared byte array.
The result frame is published only on a successful, balanced return.
"""
from dataclasses import dataclass

from tools.port import native_transfer, record_contracts, stride_contracts
from tools.port.native_leaf import UnsupportedLeaf, decode, frame_setup, index_width_gate
from tools.port.routine_probe import PROBE_D


@dataclass(frozen=True)
class Plan:
    kind: str
    slots: tuple
    packed: bool
    sentinel: bool
    cases: int
    bounds: tuple
    table: int = 0

    @property
    def uses_sram(self):
        return self.kind in ("save_copy","save_load","save_sum","save_xor","save_init")

    @property
    def columns(self):
        if self.kind in ("sprite_cost", "sprite_budget"):
            costs = ((self.table, 162, 0, 162, 1),)
            return costs if self.kind == "sprite_cost" else costs + ((0xd59589,94,28,2,33),)
        # Only host bindings contain table bytes. A recipe and its generated
        # source carry column geometry, never extracted game content.
        if self.kind == "save_init":
            return ((0xef0591,24,0,24,1),)
        if self.kind == "flag_read":
            return ((0xc4562f,10,0,10,1),)
        if self.kind in ("tile_mask","tile_release","scroll","erase_current"):
            return ((0xc43915,1026,0,1026,1),(0xc44ad7,32,0,32,1))
        if self.kind == "measure":
            return ((0xc3f054,12,0,4,4),)
        if self.kind == "stats":
            return ((0xd55000, 39, 31, 4, 64),)
        if self.kind == "permission":
            return ((0xd55000, 39, 28, 2, 64), (0xc458ab, 2, 0, 2, 3))
        if self.kind == "threshold":
            return ((self.table, 15, 6, 4, 64),)
        if self.kind == "condition":
            return ((0xc3f0b0, 14, 0, 14, 7),)
        if self.kind in ("name", "encounter"):
            return ((0xd58f23, 2, 0, 2, 17),)
        if self.kind in ("search", "eligible"):
            return ((self.table, 12, 2, 2, 64),)
        if self.kind == "equip_update":
            return ((0xd55000, 39, 31, 4, 64),)
        return ()

    def constants(self, image):
        words = []
        for base, stride, start, span, count in self.columns:
            for i in range(count):
                offset = base-0xc00000+i*stride+start
                if offset < 0 or offset+span > len(image):
                    raise UnsupportedLeaf("missing read-only column")
                for j in range(offset, offset+span, 2):
                    words.append(image[j] | image[j+1] << 8)
        if self.kind == "measure":
            # Four font pointers, followed by four read-only width windows.
            # The final byte lookup is a word read before AND #$FF.
            for i in range(0,8,2):
                ptr = words[i] | (words[i+1]&255)<<16
                pos = ptr-0xc00000
                if pos < 0 or pos+130 > len(image) or (ptr&65535)>65536-130:
                    raise UnsupportedLeaf("unbound font widths")
                words.extend(image[j] | image[j+1]<<8 for j in range(pos,pos+130,2))
        return tuple(words)

    def invalid(self):
        words = (0x5aa5,)*len(self.slots)
        if self.kind in ("record_run", "character_run"):
            yield self.bounds[0][1]+1, 0, words
        if self.kind == "color_ticks":
            _, _, valid = self.sample(15*16, 0, 0, words)
            for pos in (0xb37c, 0xb082, 0xb202, 0xb37a):
                bad = list(valid)
                bad[self.slots.index(pos)] = 0 if pos == 0xb37c else 65535
                yield 0, 0, tuple(bad)
        if self.kind == "sprite_budget":
            for count, last in ((9,1), (8,0), (8,33)):
                bad = list(words)
                start = self.slots.index(0x9f8a)
                bad[start:start+9] = [count, *([1]*7), last]
                yield 0, 0, tuple(bad)
        for lo, hi in self.bounds:
            for a in (lo-1, hi+1):
                if 0 <= a <= 65535:
                    yield a, 4, words
        if self.kind in ("permission", "threshold"):
            yield 1, 64, words
        if self.kind == "threshold":
            yield 3, 0, words
        if self.kind == "caption":
            yield 0x3000, 30, words
        if self.kind in ("tiles", "erase"):
            yield 0, 3, words
        if self.kind in ("scroll", "erase_current"):
            _, _, valid = self.sample(0, 0, 0, words)
            for addr, value in ((0x865a, 9), (0x865c, 7), (0x8660, 3)):
                if self.kind == "scroll" and addr == 0x8660:
                    continue
                bad = list(valid)
                bad[self.slots.index(addr)] = value
                yield 0, 0, tuple(bad)
        if self.kind == "equip_update":
            yield 1, 15, words
        if self.kind == "select":
            yield 0, 8, words
        if self.kind == "party_inventory":
            yield 7, 0, words
        if self.kind in ("word_fill","word_copy"):
            yield 0x3000, 66, words
            if self.kind == "word_copy":
                yield 0x3000, 2, words
        if self.kind == "reset_rows":
            yield 0, 0, words
        if self.kind == "save_copy":
            yield 0, 6, words
        if self.kind == "save_init":
            yield 0, 0, words
        if self.kind == "reserve":
            yield 0x200, 0, words
        if self.kind == "shift_x8":
            yield 0,256,words
        if self.kind in ("measure","append"):
            yield 0,0,words
        if self.kind == "action":
            for offset in (1,60,65535):
                yield 0,0,words[:-1]+(offset,)
        if self.kind == "strlen":
            yield 0,0,words
            yield 0,0,(0x3000,0x7e)+words[2:]  # No terminator before X8 wraps.
        if self.kind in ("repeat", "recording"):
            _, _, valid = self.sample(0, 0, 0, words)
            bad = [(PROBE_D+133, 0x3001), (PROBE_D+135, 0x7f)]
            if self.kind == "repeat":
                bad.extend([(0x4212, 1), (PROBE_D+123, 0), (PROBE_D+129, 1)])
            for addr, value in bad:
                w = list(valid)
                w[self.slots.index(addr)] = value
                yield 0, 0, tuple(w)
        if self.kind == "forward":
            yield 8, 0, words
            yield 0, 0, (0,)*len(words)

    def sample(self, n, a, x, inputs):
        w = list(inputs)
        row = n // 16

        def put(addr, value):
            if addr in self.slots:
                w[self.slots.index(addr)] = value
            else:
                byte(addr, value & 255)
                byte(addr+1, value >> 8)

        def byte(addr, value):
            base = addr if addr in self.slots else addr-1
            shift = 8*(addr-base)
            j = self.slots.index(base)
            w[j] = (w[j] & ~(255 << shift)) | (value << shift)

        if self.kind == "character_run":
            a = row % 89
            start = (row//89)*(88-a)//3
            for i in range(88):
                clear = (n%4 and start <= i < (88 if n%4 == 1 else start+a))
                byte(0x4a00+i, 0 if clear else 1+(i+n)%255)
        if self.kind == "record_run":
            a = (0,1,5,10,45,890,895,896)[row%8]
            start = (0,1,5,20,89,177,178,179)[row//8]
            for i in range(180):
                free = i>=start and (n%4 == 0 or n%4 == 1 and i%2 or n%4 == 2 and i%13)
                byte(0x4682+5*i, 255 if free else 0)
        if self.kind == "sprite_budget":
            put(0x9f8a, row%9)
            for i in range(8):
                put(0x9f8c+2*i, 1+(row//9 + (i if n&1 else 0))%32)
        if self.kind == "color_ticks":
            divisor = (1, 2, 17, 32767)[row//16]
            put(0xb37c, divisor)
            for group in range(4):
                put(0xaef4+2*group, (1 if n&1 else 65535) if row & (1<<group) else 0)
                for channel in range(45):
                    offset = 96*group+2*channel
                    put(0xaf02+offset, (0, 1, 65535, w[self.slots.index(0xaf02)+offset//2])[n%4])
                    for base in (0xb082, 0xb202):
                        i = self.slots.index(base)+offset//2
                        w[i] = divisor-1 if n%4 == 1 else w[i] % divisor
        if self.kind in ("pointer", "record", "export", "import", "length", "position",
                         "tiles", "erase", "highlight", "cursor", "move", "measure",
                         "scroll", "erase_current"):
            selector, record = row % 8, row//8 % 4
            for i in range(8):
                value = (record+i-selector) % 4
                if self.packed:
                    byte(0x88e4+i, value)
                else:
                    put(0x88e4+2*i, value)
            if self.kind in ("position", "erase", "scroll", "erase_current"):
                a = selector
            elif self.kind == "import":
                a = 0x9c8a
                put(a, selector if row < 32 else 65535)
                if row >= 40:
                    put(a, selector)
                    if self.packed:
                        byte(0x88e4+selector, 255)
                    else:
                        put(0x88e4+2*selector, 65535)
            else:
                put(0x8958, selector if not self.sentinel or row < 32 else 65535)
            if self.kind == "export":
                a = 0x9c8a
            if self.kind == "pointer":
                put(0x88e0, 65535 if row >= 32 else row)
            if self.kind == "length":
                a = selector if row & 32 else 0
                head = 65535 if row >= 64 else selector
                put(0x867b+82*record, head)
            if self.kind in ("tiles", "erase", "highlight", "scroll", "erase_current"):
                base = 0x8650+82*record
                width = 1+row%8
                put(base+10, width)
                put(base+53, 0x3000)
                x = row//8 % 3
                if self.kind in ("scroll", "erase_current"):
                    x = row//32
                    put(base+12, 2*(1+x))
                    put(base+16, x)
                    for i in range(2*width):
                        put(0x3000+2*i+(4*x*width if self.kind == "erase_current" else 0),
                            (0, 64, 65, 1023, 65535)[(n+i)%5])
                elif self.kind == "tiles":
                    a = row%width
                    put(0x3000+4*x*width+2*a, (65,79,64,65535)[row%4])
                elif self.kind == "highlight":
                    put(base+14, row%width)
                    put(base+16, x)
                    for i in range(width):
                        put(0x3000+4*x*width+2*i, 65 if i <= row//8 % width else 64)
            if self.kind == "cursor":
                put(0x867b+82*record, row%4)
                put(0x867f+82*record, row//4 % 4)
            if self.kind == "measure":
                a = row%17
                put(0x8650+82*record+21, row//17%4)
                put(0xb4ce, row//68)
                put(PROBE_D+14,0x3000)
                put(PROBE_D+16,0x7e)
                for j in range(17):
                    byte(0x3000+j, 0 if j == row//4%17 else 0x50+(j+n)%128)
        if self.kind == "caption":
            a, x = 0x3000, row%30
        if self.kind == "palette_copy":
            a = 1+row%5
        if self.kind == "rotation":
            put(0xb4b2, row%13)
        if self.kind == "reset_rows":
            put(0x9e2b, 0)
            put(0x9e27, row if row < 63 else 65535)
        if self.kind == "unflag":
            put(0x5d58, row)
        if self.kind == "reserve":
            a = row%32
            put(0xa1, (0x300,0x7ff0,0x8000,0xffd0)[row//32])
            put(0xa3, (0x300,0x7ff0,0x8000,0xffd0)[row//32]+row%32)
        if self.kind == "tail_select":
            put(self.slots[0], row)
        if self.kind == "mark":
            put(0x4a8c, 0x1bf+row%4)
        if self.kind == "flag_read":
            a = 1+row
        if self.kind in ("tile_mask","tile_release"):
            a = row
        if self.kind == "append":
            for off,base in ((14,0x3000),(18,0x3100)):
                put(PROBE_D+off,base)
                put(PROBE_D+off+2,0x7e)
                end = row%16 if off == 14 else row//16
                for i in range(16):
                    byte(base+i, 0 if i == end else 1+(n+i)%255)
        if self.kind == "gradient":
            a = 1+row
        if self.kind == "action":
            put(PROBE_D+136, 2*row)
        if self.kind == "strlen":
            put(PROBE_D+14,0x3000)
            put(PROBE_D+16,0x7e)
            for i in range(row):
                byte(0x3000+i, 1+(n+i)%255)
            byte(0x3000+row,0)
        if self.kind == "palette_mean":
            a = 0x240
            for i in range(96):
                if row == 0 or (row < 6 and i%6 < row):
                    put(a+2*i, 0)
        if self.kind == "restore":
            a = row%2
            put(0x9698, row//2 % 2)
        if self.kind == "condition":
            a = 1+row%6
            for i in range(7):
                byte(0x99dc+95*(a-1)+i, 1+row//48 if i == row//6 % 8 else 0)
        if self.kind == "name":
            a = 1+row%15
        if self.kind == "encounter":
            for i in range(6):
                byte(0x986f+i, (row+i)%16)
                byte(0x9fb8+78*i, row%2)
                byte(0x9fbb+78*i, (row+3)%16)
        if self.kind == "event":
            put(0xa970, 0x3000)
            put(0x3020, row%3)
            put(0x3004, row//3 % 2)
        if self.kind == "label":
            put(PROBE_D+4, row%8)
            put(0xb635+7*(row%8), row//8 % 2)
        if self.kind == "search":
            a, x = row%2, (0, 64, 128, 255)[row//2 % 4]
            for base in (0xad56, 0xad58):
                put(base, 1+row//8 % 16)
        if self.uses_sram:
            a = row%3 if self.kind == "save_load" else row%6
            if self.kind == "save_copy":
                x = row//6
        if self.kind in ("word_fill","word_copy"):
            a, x = 0x3000+row//66, row%66
            if self.kind == "word_copy":
                put(PROBE_D+14, 0x7ffe)
                put(PROBE_D+16, 0x7e)
        if self.kind in ("divide", "remainder") and row < 64:
            edges = (0, 1, 2, 255, 65535, 65536, 0x80000000, 0xffffffff)
            for pos, num in ((6, edges[row%8]), (10, edges[row//8])):
                put(PROBE_D+pos, num&65535)
                put(PROBE_D+pos+2, num>>16)
        if self.kind == "party_inventory":
            a, x = (255 if row%2 else row//2%6+1), 17
            byte(0x98a4, row//2%6+1)
            for i in range(6):
                byte(0x986f+i, 1+i)
                for j in range(14):
                    match = i == row//12%7 and j == row%14
                    byte(0x99f1+95*i+j, (0 if row%3 else 17) if match else 53)
        if self.kind in ("length", "forward"):
            if self.kind == "forward":
                a = 65535 if row >= 64 else row % 8
            for i in range(8):
                put(0x89d6+45*i, 65535 if i == (row+row//8) % 8 else (i+1) % 8)
        if self.kind in ("inventory", "equipment"):
            a = 1+row%6
            base = 0x99ce+95*(a-1)
            if self.kind == "inventory":
                x = 17
                for i in range(14):
                    byte(base+35+i, (0 if row//6 % 2 else 17) if i == row//6 % 15 else 53)
            else:
                x = 7
                for i in range(4):
                    byte(base+49+i, 7 if row//6 % 5 == i else 1)
        if self.kind == "predicate":
            a = row%6
            base = 0x9fb8+78*a
            byte(base, int(row//6 != 0))
            byte(base+3, int(row//6 == 1))
            byte(base+17, row//6 % 4)
        if self.kind in ("remove", "clear", "select", "replace"):
            remove = self.kind in ("remove", "select")
            put(0x89d2 if remove else 0x89ce, row % 2)
            if self.kind in ("select", "replace"):
                a, x = row//2 % 2, row//4 % 8
            if remove:
                put(0x89d0, 65535 if row >= 48 else row//2 % 8)
            else:
                if row >= 54:
                    put(0x89ce, 65535)
                put(0xad56, row//2 % 9)
                put(0xad58, row//2 % 9)
            for i in range(16):
                byte(0xad7a+i, (row//16+i) % 6)
        if self.kind == "party":
            byte(0x98a4, row % 7)
            for i in range(6):
                byte(0x986f+i, i+1)
                byte(0x99dc+95*i, row % 3)
                for j in range(6):
                    put(0x9a11+95*i+2*j, int(i == row//7 % 7 and j == n % 6))
        if self.kind == "cap":
            a = 0x9fb8
            byte(a+14, row % 3 == 2)
            byte(a+15, row % 3 == 1)
            byte(a+16, row//3 % 6)
            if row >= 48:
                x = 0
        if self.kind in ("priority", "lowest"):
            if self.kind == "priority":
                a, x = row%7, 2
            for i in range(6):
                byte(0x986f+i, (row+i) % 6)
            for i in range(4):
                base = 0x99ce+95*i
                byte(base+94, int(row % 3 == 0))
                byte(base+14+row%7, 2)
                put(base+71, (row+i)%5)
                put(base+10, 64)
        if self.kind == "unlink":
            for i in range(6):
                base = 0x9fb8+78*i
                byte(base, (row+i) % 2)
                byte(base+2, row % 3 == 0)
                byte(base+3, row % 3 == 1)
                byte(base+4, (row+i) % 6)
        if self.kind == "bits":
            a, x = 1+row%64, row//64
        if self.kind in ("stats", "equip_update"):
            a = 1+row%6
            if self.kind == "equip_update":
                x = row//6%15
            base = 0x99ce+95*(a-1)
            for i in range(14):
                byte(base+35+i, (n+7*i) % 64)
            for i in range(4):
                byte(base+49+i, (1+(row+i) % 14) if (row//6 >> i) & 1 else 0)
        if self.kind == "permission":
            a, x = 1+row%6, row//6
        if self.kind == "threshold":
            a, x = (1, 2, 4)[row%3], row//3
        if self.kind in ("recording", "repeat"):
            def dp(offset, value):
                put(PROBE_D+offset, value)
            dp(123, 0x4000 | (0x8000 if row%4 else 0))
            dp(133, 0x7ffe if row & 4 else 0x3000)
            dp(135, 0x7e)
            dp(137, (0, 1, 254, 65535)[row//8 % 4])
            current = w[self.slots.index(PROBE_D+119)] | w[self.slots.index(PROBE_D+121)]
            dp(139, current if row%4 == 1 else current ^ 0x8000)
            if self.kind == "repeat":
                put(0x4212, row*2)
                put(0x436c, row//32)
                dp(129, (0, 2, 0x8000, 0x8001)[row%4])
                for channel in (0, 2):
                    held = w[self.slots.index(PROBE_D+119+channel)] & 65520
                    state = (row//4+channel) % 3
                    dp(101+channel, held if state else held ^ 0x8000)
                    dp(113+channel, 0 if state == 1 else 3)
        return a, x, tuple(w)


def domain(code, helpers):
    """Choose test data and arrays from data accesses, not caller PCs."""
    ops = [row[1:] for row in code]
    values = {v for _, _, v in ops}
    indexed = {v for _, mode, v in ops if mode in ("absx", "absy")}
    windows, bounds = [], []
    cases = 1024
    sentinel = ("CMP", "immm", 65535) in ops
    if (helpers == {"scalar"} and indexed == {0} and
            {0xaef4,0xaf02,0xb082,0xb202,0xb37c,0x382} <= values and
            ops.count(("JSL","absl",0xc0856b)) == 1):
        kind, cases = "color_ticks", 64*16
        windows = [(0x380,130), (0xaef4,0xb382-0xaef4)]
    elif not helpers and indexed == {0x4682} and {0x4a6a,896,0xff01,0xff02,5} <= values:
        # The final candidate probes the flag at offset 899 as a word.
        kind, windows, bounds = "record_run", [(0x467c,906)], [(0,896)]
    elif not helpers and indexed == {0x4a00} and {88,0xff03,128} <= values:
        kind, windows, bounds, cases = "character_run", [(0x49fe,92)], [(0,88)], 89*4*16
    elif not helpers and not indexed and {0xf10741,0xe94c0f} & values and ops[0] == ("DEC","imp",0):
        kind, bounds = "sprite_cost", [(1,32)]
    elif helpers == {"scalar","nested:sprite_cost"} and indexed == {0x9f8c} and (
            {0x9f8a,0xd59589,94,32} <= values):
        kind, windows, cases = "sprite_budget", [(0x9f8c,16)], 9*32*16
    elif not helpers and not indexed and {0xa1,0xa3,0x200,0x2b} <= values and len(code) == 18:
        kind, cases = "reserve", 2048
    elif not helpers and {0x5d58,0x116a,24,30,0x7fff} <= values and indexed == {0}:
        kind, windows = "unflag", [(0x119a,12)]
    elif helpers == {"poll"} and {0x89ca,0x98a4,0x827e,0x9623} <= values and indexed == {0}:
        kind, windows, cases = "row_clear", [(0x8272,144)], 8*7*16
    elif not helpers and 0xc43915 in values and 0xc44ad7 in values and indexed == {0}:
        kind, cases = "tile_mask", 16384
        windows = [(0x1ad6,128)]
    elif helpers == {"nested:tile_mask"} and not indexed:
        kind, cases = "tile_release", 16384
    elif not indexed and {0x7f7900,0x7f7a00,0x7f7b00,0x240} <= values:
        kind, cases = "blend", 128
        windows = [(0x240,192)]+[(0x17900+256*j,192) for j in range(6)]
        if "nested:delta" in helpers:
            kind, bounds = "gradient", [(1,8)]
            windows.append((0x17800,192))
    elif not indexed and [op for op,mode,v in ops] == [
            "STA","TXA","SEC","SBC","XBA","AND","JSL","PLD"]:
        kind = "delta"
    elif (not indexed and helpers == {"signed"} and len(code) == 5 and ops[0][:2] == ("LDA","immm")
          and ops[0][2] < 256 and [op for op,_,_ in ops] == ["LDA","JMP","JSL","LDY","RTL"]):
        kind, cases = "tail_select", 4096
        windows = [(0x88e4+ops[0][2],2)]
    elif indexed == {0x9ff0,0x9ff1} and 0x4a8c in values:
        kind, windows = "mark", [(0x9ff0+8*78,4)]
    elif not helpers and indexed == {0x9c08,0xb580} and 0xc4562f in values:
        kind, bounds, cases = "flag_read", [(1,2288)], 2288*16
        windows = [(0x9c08,130),(0xb600,158)]
    elif {0x9e2b,0x9e27} <= values and indexed == {0x9d23}:
        kind, windows = "reset_rows", [(0x9d22,34)]
    elif not helpers and indexed == {0} and ("STA","absx",0) in ops and (
            ops.count(("LDA","dp",14)) == 2 and ("XBA","imp",0) in ops):
        kind, bounds, cases = "word_fill", [(0x3000,0x3001)], 2112
        windows = [(0x2ffe,70)]
    elif not helpers and indexed == {0} and ("LDA","dpindly",14) in ops and ("LSR","abs",165) in ops:
        kind, bounds, cases = "word_copy", [(0x3000,0x3001)], 2112
        windows = [(0x2ffe,70), (0x7ffe,64)]
    elif not helpers and not indexed and {("ROL","dp",v) for v in (6,8,10,12)} <= set(ops):
        kind, cases = "divide", 2048
    elif helpers == {"nested:divide"} and not indexed and (
            {("SBC","dp",8), ("SBC","dp",12)} & set(ops)):
        kind, cases = "divide", 2048
    elif "nested:position" in helpers and indexed == set() and 0x8958 in values:
        kind = "move"
    elif "nested:party" in helpers and not indexed and 0x9696 in values:
        kind = "party"
    elif "nested:cap" in helpers and indexed in ({19}, {25}):
        kind, bounds = "cap", [(0x9fb8,0x9fb8)]
        windows = [(0x9fb8,30)]
    elif "nested:inventory" in helpers and indexed == {0} and 0x986f in values:
        kind, cases = "party_inventory", 1344
        windows = [(0x986e,8)]
    elif "nested:stats" in helpers and 0x99ff in values and indexed == {0}:
        kind, bounds, cases = "equip_update", [(1,6)], 1440
        windows = [(0x99ce, 6*95)]
    elif "nested:eligible" in helpers and {0xad56,0xad58,0xad5a,0xad6a} <= values:
        kind, bounds, cases = "search", [(0,1)], 2048
        windows = [(0xad5a,34)]
    elif values.intersection((0xf68211, 0xd57b68)) and not indexed and len(code) == 25:
        kind = "eligible"
    elif helpers == {"countdown", "recording"} and 0x7e436c in values:
        kind = "repeat"
        windows = [(PROBE_D+101, 40)]
    elif not helpers and ops.count(("STA","dpindl",133)) == 3 and len(code) == 31:
        kind = "recording"
        windows = [(PROBE_D+119, 22), (0x3000, 6), (0x7ffe, 6)]
    elif "copy" in helpers:
        if (helpers == {"scalar","fill","copy","strlen"} and not indexed
                and {0x6000,0x30,0x591,0xef} <= values and ops[0] in (
                    ("LDY","immx",1280), ("LDY","immx",1360))
                and ("LDX","immx",ops[0][2]) in ops and ops[-1][0]=="PLD"):
            kind, bounds, cases = "save_init", [(0,5)], 96
        elif helpers == {"copy","strlen"} and not indexed and ("LDA","dpindl",6) in ops:
            kind, cases = "append", 4096
            windows = [(0x3000,32),(0x3100,16)]
        elif (not indexed and {0x6000,0x30} <= values and values.intersection((1280,1360))
                and ops[-2][0] == "JSL" and ops[-1][0] == "PLD"):
            kind, bounds, cases = "save_copy", [(0,5)], 576
        elif indexed == {0} and {0x6020,0x97f5,0x99ce,0xb600} <= values and frame_load(ops):
            kind, bounds, cases = "save_load", [(0,2)], 96
            windows = [(0x97f4,474), (0x99ce,698), (0xb600,158 if 0xaa0 in values else 78)]
        elif indexed in ({0x9cd7}, {0x9cf5}):
            kind, bounds, cases = "caption", [(0x3000, 0x3000)], 960
            windows = [(0x3000, 32), (next(iter(indexed))-1, 32)]
        elif not indexed and 0x7800 in values and 0x2e0 in values:
            kind, bounds, cases = "palette_copy", [(1, 5)], 320
            windows = [(0x240, 192), (0x17800, 192)]
        elif not indexed and {0x200,0x7e,0x7f} <= values and len(code) <= 34:
            kind, cases = "palette_bank", 256
            windows = [(0x200,512), (0x10000,512)]
        else:
            raise UnsupportedLeaf("unbound transfer")
    elif not indexed and 0x6020 in values and ("LDA","dpindl",6) in ops and (
            ("LDY","immx",1280) in ops or ("LDY","immx",1360) in ops):
        kind = "save_xor" if ("EOR","dp",2) in ops else "save_sum"
        bounds, cases = [(0,5)], 192
    elif indexed == {0x200} and 0xb4b2 in values:
        kind, windows = "rotation", [(0x302, 14)]
    elif indexed == {0x240} and 0x1be in values:
        kind, windows, cases = "palette_clear", [(0x240, 448)], 256
    elif indexed == {0} and {0x43d0,0x43d2,0x43d4,0x60} <= values:
        kind, bounds, cases = "palette_mean", [(0x240,0x240)], 256
        windows = [(0x240, 192)]
    elif {0x9698,0x969a,0x96a2,0x9a19} <= values:
        kind, bounds = "restore", [(0,1)]
        # The helper's byte store at $9697 binds the low half of the
        # caller's unaligned $9698 flag. Start the array on its high half.
        windows = [(0x9699,18), (0x99ce,4*95)]
    elif indexed == {0} and 0xc3f0b0 in values:
        kind, bounds, cases = "condition", [(1,6)], 5376
        windows = [(0x99ce,6*95)]
    elif 0xd58f23 in values and {0xb680,0xb630} & values and not indexed:
        kind, bounds, cases = "name", [(1,15)], 480
    elif 0xd58f23 in values and indexed == {0x986f, 0x9fb8, 0x9fbb}:
        kind = "encounter"
        windows = [(0x986e,8), (0x9fb8,6*78)]
    elif 0xa970 in values and indexed == {4,7,32,34}:
        kind, windows = "event", [(0x3000,36)]
    elif 0xb630 in values and indexed == {5} and ("STA","dp",34) in ops:
        kind, windows = "label", [(0xb630,56)]
    elif values.intersection((0xf82915, 0xd58a50)) and indexed == {0x99d3}:
        kind, bounds, cases = "threshold", [(1, 4)], 3072
        windows = [(0x99ce, 4*95)]
    elif 0xd55000 in values and 0x99f1 in values and ("LDY","immx",95) in ops:
        kind, bounds, cases = "stats", [(1, 6)], 1536
        windows = [(0x99ce, 6*95)]
    elif 0xd55000 in values and 0xc458ab in values:
        kind, bounds, cases = "permission", [(1, 6)], 6144
    elif "pointer" in helpers:
        kind = "pointer"
        windows = [(0x85fe, 5*82)]
    elif "count" in helpers and len(ops) == 2:
        kind, cases = "forward", 1040
    elif 82 in values and ("signed" in helpers or 0x88e4 in indexed):
        windows = [(0x8650, 4*82), (0x88e4, 16)]
        if "count" in helpers:
            kind, cases = "length", 1056
        elif {0xc3f054,0xc3f056,0xb4ce} <= values and 21 in indexed:
            kind, bounds, cases = "measure", [(0,16)], 2176
            windows.append((0x3000,18))
        elif {"nested:tile_mask", "nested:erase"} <= helpers and {0x8685,0x865a,0} <= indexed:
            kind = "scroll" if 0x865c in indexed else "erase_current"
            bounds, cases = [(0,7)], 8*4*3*16
            windows.append((0x3000, 96))
        elif 0x8685 in indexed and 0x865a in indexed and 0 in indexed:
            kind, bounds = "erase", [(0,7)]
            windows.append((0x3000, 96))
        elif {0,10,53} <= indexed and 0x8958 in values:
            if 0x4f in values:
                kind, bounds = "tiles", [(0,7)]
            elif 19 in indexed and 16 in indexed:
                kind = "highlight"
            else:
                raise UnsupportedLeaf("unbound tile operation")
            windows.append((0x3000, 96))
        elif {0x9684,0x9686,0x9688,0x968a,0x89d4} <= values:
            kind = "cursor"
            windows.append((0x89d4, 7*45+1))
        elif ops[0] == ("STY","dp",2) and 0x865e in indexed:
            kind, bounds = "position", [(0, 7)]
        elif 0x865e in indexed and ("STA","absx",0) in ops:
            kind, bounds = "export", [(0x9c8a, 0x9c8a)]
            windows.append((0x9c8a, 12))
        elif 0x865e in indexed and ("LDA","absy",0) in ops and (0x88e4 in indexed or "signed" in helpers):
            kind, bounds = "import", [(0x9c8a, 0x9c8a)]
            windows.append((0x9c8a, 12))
        elif 0x8958 in values and len(code) <= 22:
            kind = "record"
        else:
            raise UnsupportedLeaf("unbound record input")
    elif 0x99f1 in values and ("LDY","immx",95) in ops and 14 in values and len(code) < 40:
        kind, bounds, cases = "inventory", [(1, 6)], 2880
        windows = [(0x99ce, 6*95)]
    elif indexed == set(range(0x99ff, 0x9a03)):
        kind, bounds = "equipment", [(1, 6)]
        windows = [(0x99ce, 6*95)]
    elif indexed == {0x9fb8, 0x9fbb, 0x9fc9}:
        kind, bounds = "predicate", [(0, 5)]
        windows = [(0x9fb8, 6*78)]
    elif indexed == {0xad7a, 0xad82, 0x9ff6}:
        kind = "remove" if 0x89d0 in values else "clear"
        if "nested:remove" in helpers or "nested:clear" in helpers:
            kind, bounds = ("select" if kind == "remove" else "replace"), [(0,1)]
        windows = [(0xad7a, 18), (0x9fb8, 6*78)]
    elif {14,15,16} <= indexed and indexed.intersection((0x9a15, 0x9a1b)):
        kind, bounds = "cap", [(0x9fb8, 0x9fb8)]
        windows = [(0x9fb8, 30), (0x99ce, 6*95), (0x983c, 12)]
    elif {0x986f, 0x9a2c, 0x9a15} <= indexed:
        kind = "priority" if 0 in indexed else "lowest"
        bounds = [(0, 6)] if kind == "priority" else []
        windows = [(0x986e, 8), (0x99ce, 4*95+2)]
    elif {0x9fb8, 0x9fba, 0x9fbb, 0x9fbc} <= indexed and (0x14 in indexed or "clear5" in helpers):
        kind = "unlink"
        windows = [(0x9fb8+i*78, 6) for i in range(6)]+[(0x99ce, 6*95)]
    elif 0x986f in indexed and 0x98a4 in values and 0x99ce in values and len(code) < 75:
        kind = "party"
        windows = [(0x986e, 8), (0x99ce, 6*95)]
    elif indexed == {0, 0x2baa} and 0x99dc in values:
        kind, cases = "reset", 512
        windows = [(0x2baa, 60), (0x99ce, 6*95)]
    elif 0xc4562f in values and 0x9c08 in values:
        kind, bounds, cases = "bits", [(1, 64)], 2048
        windows = [(0x9c08, 8)]
    elif 0x8968 in values and indexed == {0}:
        kind = "digits"
        windows = [(0x8966, 4)]
    elif not indexed and ("STA","absl",0x4202) in ops:
        kind = "multiply"
    else:
        raise UnsupportedLeaf("no bounded window domain")
    return kind, windows, tuple(bounds), cases, sentinel


def frame_load(ops):
    """Recognize the three payload lengths for the source's own slot stride."""
    sizes = [v for op, mode, v in ops if (op,mode) == ("LDY","immx")]
    lengths = [ops[i-1][2] for i,(op,mode,v) in enumerate(ops)
               if (op,mode) == ("JSL","absl") and ops[i-1][:2] == ("LDA","immm")]
    return sizes in ([2560],[2720]) and lengths == [473,698,sizes[0]//2-32-473-698]


def is_strlen(child, code):
    return child.bare and child.entry_m == (16,) and child.ret == "RTL" and [
        row[1:] for row in code] == [
            ("SEP","imm8",48), ("LDY","immx",255), ("INY","imp",0), ("LDA","dpindly",14),
            ("BNE","rel8",-5), ("REP","imm8",48), ("TYA","imp",0), ("RTL","imp",0)]


def child_contract(calls, target):
    if calls.contracts[target] == {("JSL", True, False)}:
        if calls.image[target-0xc00000:target-0xc00000+2] == b"\xe2\x20":
            fill = native_transfer.lower_transfer(calls.image,target,True)
            if fill.destination != 14 or fill.copy:
                raise UnsupportedLeaf("fill ABI")
            return "fill", (), ""
        from tools.port.queue_contracts import path
        path(calls,target,[("STZ","absx",v) for v in range(16,21)]+[("RTL","imp",0)],m8=True)
        return "clear5", (), ""
    child = calls.scan(target)
    code = decode(calls.image, child)
    if is_strlen(child, code):
        return "strlen", (), ""
    if child.ret == "RTL" and child.entry_m == (16,) and child.end-target == 15 and (
            "dpindly" in {row[2] for row in code}):
        transfer = native_transfer.lower_transfer(calls.image, target, False)
        if (transfer.destination, transfer.source) != (14, 18):
            raise UnsupportedLeaf("transfer ABI")
        return "copy", (), ""
    if child.ret == "RTS" and child.entry_m == (8,) and child.end-target == 59 and (
            [row[1:] for row in code[:7]] == [
                ("REP","imm8",48), ("LDA","dp",123), ("BEQ","rel8",42), ("AND","immm",16384),
                ("BEQ","rel8",37), ("DEC","dp",129), ("BNE","rel8",43)]):
        return "countdown", (PROBE_D+123, PROBE_D+129), ""
    if 16 not in child.entry_m or len(child.exits) > 2:
        raise UnsupportedLeaf("window helper width")
    if child.ret == "RTS" and not calls.edges[target] and ("STA","dpindl",133) in [i[1:] for i in code]:
        plan, short, body = compile_window(calls, child)
        if plan.kind != "recording" or short:
            raise UnsupportedLeaf("recording ABI")
        # Private helper uses an out-of-band failure bit, never a valid A value.
        text = body.replace("return 65535u;", "{ out[2]=256u; return 65535u; }")
        return "recording", plan.slots, text.replace("rule_", "leaf_")
    if (child.bare and child.ret == "RTL" and [ins[1:] for ins in code] == [
            ("TAX","imp",0), ("LDA","absx",0x88e4), ("AND","immm",255),
            ("BIT","immm",128), ("BEQ","rel8",3), ("ORA","immm",65280), ("RTL","imp",0)]):
        return "signed", (), ""
    if child.ret == "RTS":
        pointer = record_contracts.recognize(calls, child, code)
        if pointer and pointer.kind == "pointer":
            return "pointer", pointer.slots, pointer.emit(child.signature)
        counter = stride_contracts.recognize(calls, child, code)
        if counter and counter.kind == "count":
            return "count", counter.slots, counter.emit(child.signature)
    leaf, text, cells = calls.resolve(target)
    if leaf.dp_args or leaf.frame_bytes or "static const" in text:
        raise UnsupportedLeaf("unbound helper memory")
    return "scalar", cells, text


def flow_shapes(code, edges, gates=(), *, word_stack=False):
    """Prove width and temporary stack at every join, including loop headers."""
    incoming = {}
    positions = {pc: i for i, (pc, *_) in enumerate(code)}
    pending = [(0, False, ())]
    while pending:
        i, short, stack = pending.pop()
        pc, op, mode, val = code[i]
        if pc in gates:
            short = False
        if (op in ("SEP", "REP") and val == 32) or (op == "REP" and val == 48):
            short = op == "SEP"
        if pc in incoming:
            if incoming[pc] != (short, stack):
                raise UnsupportedLeaf("width or stack join")
            continue
        incoming[pc] = short, stack
        if op in ("JSR", "JSL"):
            short = False
        if op in ("PHA", "PHB", "PHX", "PHY"):
            if op in ("PHX","PHY") and not word_stack:
                raise UnsupportedLeaf("unbound index push")
            if (op == "PHA" and short) or len(stack) >= (3 if word_stack else 2):
                raise UnsupportedLeaf("unsupported push")
            stack = (*stack, pc)
        elif op in ("PLX", "PLY", "PLA"):
            if not stack or (code[positions[stack[-1]]][1] == "PHB") != (op == "PLA" and short):
                raise UnsupportedLeaf("unsupported pull")
            stack = stack[:-1]
        if pc in edges:
            if edges[pc] not in positions:
                raise UnsupportedLeaf("escaping branch")
            pending.append((positions[edges[pc]], short, stack))
        if i+1 < len(code) and op not in ("BRA", "JMP", "RTS", "RTL"):
            pending.append((i+1, short, stack))
    if len(incoming) != len(code):
        raise UnsupportedLeaf("unreachable window site")
    return incoming


def emit_transfer(emit, index, windows, frame, reject, kind):
    """Resolve two DP long pointers to whole compact spans before copying."""
    if frame < 22:
        raise UnsupportedLeaf("short transfer frame")
    emit("{")
    for name, offset in (("src",18), ("dst",14)):
        pos = index[PROBE_D-frame+offset]
        if index[PROBE_D-frame+offset+2] != pos+2:
            raise UnsupportedLeaf("discontinuous transfer pointer")
        emit(f"uint32_t {name}=p[{pos}]|(p[{pos+1}]<<8)|(p[{pos+2}]<<16);")
        if kind == "save_copy" or (kind == "save_load" and name == "src"):
            emit(f"if ({name}<0x306000u || {name}+a>0x308000u) {reject}")
            emit(f"{name}-=0x306000u;")
            continue
        for i, (base, length) in enumerate(windows):
            start = 0x7e0000+base
            emit(("else " if i else "")+f"if ({name}>={start}u && {name}+a<={start+length}u) "
                 f"{name}={name}-{start}u+{index[base]}u;")
        emit("else "+reject)
    # Copy downwards even for overlapping spans; preserve the B byte and CV.
    src = "save" if kind in ("save_copy","save_load") else "p"
    dst = "save" if kind == "save_copy" else "p"
    emit(f"y=a; while (y) {{ --y; a=(a&65280u)|{src}[src+y]; {dst}[dst+y]=a; }}")
    emit("y=65535u; n=1; z=0; }")


def nested_helpers(ops):
    """Admissible child layouts for one additional level of window calls."""
    if (ops and ops[0] == ("LDA","dp",8) and ("STA","abs",0xb4) in ops and
            ("ROL","abs",0xb4) in ops and sum(op == "JSL" for op, _, _ in ops) == 1):
        return {"divide"}
    values = {v for _, _, v in ops}
    if {0x9f8a,0x9f8c,0xd59589} <= values:
        return {"sprite_cost"}
    if {0x8685,0x865a,0xc44af7,0xc436d7} <= values:
        return {"tile_mask","erase"}
    if 0x7f7900 in values and 0x7800 in values:
        return {"delta"}
    if 0x3ff in values and 0x40 in values and len(ops) == 7:
        return {"tile_mask"}
    if {0xad56,0xad58,0xad5a,0xad6a} <= values:
        return {"eligible"}
    if 0x99ff in values and ops.count(("REP","imm8",32)) >= 3:
        return {"stats"}
    if {0x986f,0x98a4,255} <= values:
        return {"inventory"}
    if {0xada2,0x9623,0x9ff6} <= values:
        return {"remove","clear"}
    if len(ops) == 5 and 0x8958 in values:
        return {"position"}
    if len(ops) == 7 and 0x9696 in values:
        return {"party"}
    if len(ops) < 24 and any(("LDA","absy",v) in ops for v in (19,25)):
        return {"cap"}
    return set()


def emit_nested(emit, target, args, slots, readonly, d, reject):
    """Gather compact runs rather than materializing hundreds of expressions."""
    take, give = [], []
    i = 0
    while i < len(args):
        start, pos = i, slots.index(args[i])
        i += 1
        while i < len(args) and pos+i-start < len(slots) and slots[pos+i-start] == args[i]:
            i += 1
        loop = f"for (unsigned k=0;k<{i-start};++k)"
        take.append(f"{loop} h[{start+3}+k]=w[{pos}+k];")
        give.append(f"{loop} w[{pos}+k]=h[{start+3}+k];")
    emit(f"{{ uint16_t h[{3+len(args)+readonly}];")
    emit(f"h[0]={d}; h[1]=0; h[2]=c|(z<<1)|(v<<6)|(n<<7);")
    for line in take:
        emit(line)
    if readonly:
        emit(f"for (unsigned k=0;k<{readonly};++k) h[{3+len(args)}+k]=out[{3+len(slots)}+k];")
    emit(f"a=leaf_{target:06x}(a,x,y,h);")
    emit(f"if (h[2]&256u) {reject}")
    emit("x=h[0]; y=h[1]; c=h[2]&1; z=(h[2]>>1)&1; v=(h[2]>>6)&1; n=h[2]>>7;")
    for line in give:
        emit(line)
    emit("}")


def indirect(emit, index, offset, long):
    pos = index[offset]
    if index[offset+1] != pos+1 or (long and index[offset+2] != pos+2):
        raise UnsupportedLeaf("non-contiguous indirect pointer")
    emit(f"j=p[{pos}]|(p[{pos+1}]<<8)"+(f"|(p[{pos+2}]<<16)" if long else "")+";")


def compile_window(calls, leaf, *, private=False, caller_frame=0, fragments=None):
    code = decode(calls.image, leaf, index_gates=True) if fragments is None else fragments
    _, frame, _ = frame_setup(calls.image, leaf)
    if frame > 64 or len(code) > 256:
        raise UnsupportedLeaf("window complexity")
    helpers, definitions, nested = {}, {}, {}
    poll = None
    allowed = set() if private else nested_helpers([r[1:] for r in code])

    def include(target):
        if target == leaf.start:
            raise UnsupportedLeaf("recursive window")
        if target in helpers:
            return
        try:
            kind, cells, text = child_contract(calls, target)
        except UnsupportedLeaf:
            if not allowed or target not in calls.edges[leaf.start].values():
                raise
            child = calls.scan(target)
            if child.entry_m != (16,) or len(child.exits) != 1:
                raise UnsupportedLeaf("nested window entry")
            if "divide" in allowed and (frame or not child.bare or child.ret != "RTL" or calls.edges[target]):
                raise UnsupportedLeaf("nested divider frame")
            sub, short, body = compile_window(calls, child, private=True, caller_frame=frame)
            if sub.kind not in allowed or short != (sub.kind == "stats"):
                raise UnsupportedLeaf("incompatible nested layout")
            # Child DP scratch sits immediately below the caller's frame.
            cells = tuple(v-frame if 0x1c00 <= v < 0x1e00 else v for v in sub.slots)
            helpers[target] = "nested:"+sub.kind, cells
            nested[target] = sub
            definitions[target] = body.replace("rule_", "leaf_")
            return
        helpers[target] = kind, cells
        if kind == "scalar":
            for dependency in calls.compiled[target][0].callees:
                include(dependency)
        if text:
            definitions[target] = "static "+text

    for target in calls.edges[leaf.start].values():
        if target == 0xc08756 and frame == 14 and len(calls.edges[leaf.start]) == 1:
            from tools.port import poll_contracts
            child = calls.scan(target)
            poll, _, body = poll_contracts.compile_poll(calls,child)
            if poll.kind != "poll":
                raise UnsupportedLeaf("wrong nested wait")
            helpers[target] = "poll",poll.slots
            sig = child.signature.replace("leaf_", "rule_")
            prefix, _, outer = body.partition(sig)
            outer = outer.replace("return 65535u;", "{ out[2]=256u; return 65535u; }")
            definitions[target] = (prefix+"static "+sig+outer).replace("rule_", "leaf_")
        else:
            include(target)
    kinds = {k for k, _ in helpers.values()}
    kind, windows, bounds, cases, sentinel = domain(code, kinds)
    if kind in ("recording", "repeat") and (frame or leaf.ret != "RTS"):
        raise UnsupportedLeaf("controller frame")
    cells = {v for _, slots in helpers.values() for v in slots}
    if "count" in kinds and frame:
        raise UnsupportedLeaf("nested private counter")
    fixed = set()
    if kind == "repeat":
        fixed.add(0x436c)
    for pc, op, mode, v in code:
        if mode == "abs" and op not in ("JMP", "JSR"):
            if v < 8 or 0x1bff <= v < 0x2000 or v >= 65535:
                raise UnsupportedLeaf("reserved window word")
            fixed.add(v)
        if mode == "dp":
            if (v >= frame+32 and not (kind in ("recording","repeat") and 101 <= v <= 139)
                    and not (kind == "label" and v == 34)):
                raise UnsupportedLeaf("external window DP")
            fixed.add(PROBE_D-frame+v)
        if mode == "dpindly" and kind == "word_copy":
            fixed.update((PROBE_D+14,PROBE_D+16))
        if mode in ("dpind","dpindl","dpindly") and kind in ("gradient","blend","measure","append"):
            if v+(2 if mode == "dpind" else 3) > frame:
                raise UnsupportedLeaf("external indirect pointer")
            fixed.add(PROBE_D-frame+v)
            if mode != "dpind":
                fixed.add(PROBE_D-frame+v+2)
    # Merge intersecting spans; an odd word is one byte of each neighbor.
    # Keep explicit callee words as stable ABI anchors.
    for base, length in windows:
        cells.update(range(base, base+length, 2))
    if any(v+1 in cells for v in cells):
        raise UnsupportedLeaf("overlapping helper layout")
    for pos in sorted(fixed):
        for byte in (pos, pos+1):
            if byte not in cells and byte-1 not in cells:
                if byte+1 in cells:
                    if byte-2 in cells:
                        raise UnsupportedLeaf("unrepresentable packed gap")
                    cells.add(byte-1)
                else:
                    cells.add(byte)
    slots = tuple(sorted(cells))
    limit = {"palette_bank":540, "save_load":700, "gradient":800, "blend":700,
             "color_ticks":700, "record_run":480}.get(kind,360)
    if len(slots) > limit or any(v+1 in cells for v in slots):
        raise UnsupportedLeaf("unsafe window size")
    packed = "signed" in kinds or (kind in ("move","pointer") and 0x88ec not in cells)
    table = 0
    if kind == "threshold":
        tables = {v for _, op, mode, v in code if (op, mode) == ("LDA", "abslx")}
        if len(tables) != 1 or not tables <= {0xf82915, 0xd58a50}:
            raise UnsupportedLeaf("ambiguous threshold column")
        table = tables.pop()
    if kind == "eligible":
        tables = {v for _, op, mode, v in code if (op, mode) == ("LDA","abslx")}
        if len(tables) != 1 or not tables <= {0xf68211,0xd57b68}:
            raise UnsupportedLeaf("ambiguous eligibility table")
        table = tables.pop()
    if kind == "sprite_cost":
        tables = {v for _, op, mode, v in code if (op, mode) == ("LDA","abslx")}
        if len(tables) != 1 or not tables <= {0xf10741,0xe94c0f} or leaf.ret != "RTS":
            raise UnsupportedLeaf("ambiguous sprite cost table")
        table = tables.pop()
    if kind in ("search", "sprite_budget"):
        table = next(iter(nested.values())).table
    plan = Plan(kind, slots, packed, sentinel, cases, bounds, table)
    if poll is not None:
        if kind != "row_clear":
            raise UnsupportedLeaf("unbound poll visits")
        plan = poll_contracts.ClearPlan(kind,slots,packed,sentinel,cases,bounds,
                                        pad=poll.pad,pad_entry=poll.pad_entry)
    if any(sub.columns != plan.columns[:len(sub.columns)] for sub in nested.values()):
        raise UnsupportedLeaf("nested constant layout")
    return emit_window(calls, leaf, code, plan, windows, helpers, definitions, nested,
                       private, caller_frame, fragments is not None)


def emit_window(calls, leaf, code, plan, windows, helpers, definitions, nested,
                private, caller_frame, fragmented, *, shared=False):
    """Lower the checked CFG. Shared callees borrow the root's transactional scratch."""
    _, frame, saved = frame_setup(calls.image, leaf)
    kind, slots = plan.kind, plan.slots
    if shared:
        slots = slots[:plan.mutable]
    index = {v+j: 2*i+j for i, v in enumerate(slots) for j in range(2)}
    lines = []
    emit = lines.append
    reject = "{ out[2]=256u; return 65535u; }" if private else "return 65535u;"
    for lo, hi in (() if shared and private else plan.bounds):
        test = f"first > {hi}u" if lo == 0 else f"first < {lo}u || first > {hi}u"
        emit(f"if ({test}) {reject}")
    if kind in ("permission", "threshold"):
        emit(f"if (second >= 64u) {reject}")
    if kind == "threshold":
        emit(f"if (first == 3u) {reject}")
    if kind == "caption":
        emit(f"if (second>=30u) {reject}")
    if kind == "save_copy":
        emit(f"if (second>=6u) {reject}")
    if kind in ("word_fill","word_copy"):
        emit(f"if (second>=66u) {reject}")
    if kind == "select":
        emit(f"if (second>=8u) {reject}")
    if kind == "party_inventory":
        emit(f"if (first!=255u && (first<1u || first>6u)) {reject}")
    if kind == "equip_update":
        emit(f"if (second>=15u) {reject}")
    if kind == "search":
        emit(f"if (third>=64u) {reject}")
    if kind in ("tiles","erase"):
        emit(f"if (second>=3u) {reject}")
    count = len(slots)
    if plan.uses_sram:
        emit(f"uint8_t *save=(uint8_t*)(out+{count+3});")
    if kind == "save_init":
        if frame != 28 or [helpers[calls.edges[leaf.start][pc]][0] for pc,op,_,_ in code
                          if op in ("JSR","JSL")] != ["scalar","fill","strlen","copy"]:
            raise UnsupportedLeaf("save initialization order")
        record = code[0][3]
        emit(f"const uint8_t *header=save+8192; uint32_t start=first*{record}u;")
    if not (shared and private):
        emit(f"uint16_t w[{count}];")
        emit(f"for (unsigned i=0; i<{count}; ++i) w[i]=out[i+3];")
        if shared:
            emit(f"const uint16_t *data=out+{3+count};")
            plan.entry_guards(emit, reject)
    if kind == "sprite_budget":
        start = slots.index(0x9f8a)
        emit(f"if (w[{start}]>8u) {reject}")
        emit(f"for (unsigned i=0; i<w[{start}]; ++i) "
             f"if (!w[{start+1}+i] || w[{start+1}+i]>32u) {reject}")
    if kind == "color_ticks":
        # The divisor sits in the unused end of the last 48-word group.
        # Only 15 colors (45 channels) per group are traversed. Each sum
        # fits a word and can require at most one subtraction.
        emit(f"uint16_t divisor=w[{slots.index(0xb37c)}];")
        emit(f"if (!divisor || divisor>32767u) {reject}")
        emit("for (unsigned g=0;g<4;++g) for (unsigned k=0;k<45;++k) {")
        for base in (0xb082,0xb202):
            emit(f"    if (w[{slots.index(base)}+48*g+k]>=divisor) {reject}")
        emit("}")
    if kind in ("scroll", "erase_current"):
        selector = f"((uint8_t*)(w+{slots.index(0x88e4)}))[first]" if plan.packed else f"w[{slots.index(0x88e4)}+first]"
        emit(f"uint16_t id={selector}; if (id>=4u) {reject}")
        emit(f"uint16_t *r=w+{slots.index(0x8650)}+41*id;")
        emit(f"if (!r[5] || r[5]>8 || r[6]<2 || r[6]>6 || (r[6]&1) || "
             f"(((uint8_t*)r)[53]|(((uint8_t*)r)[54]<<8))!=0x3000) {reject}")
        if kind == "erase_current":
            emit(f"if (r[8]>=r[6]/2u) {reject}")
    if kind == "reset_rows":
        emit(f"if (w[{slots.index(0x9e2b)}]) {reject}")
    if kind == "row_clear":
        row = slots.index(0x89ca)
        emit(f"if (w[{row}]!=65535u && (w[{row}]>6u || (w[{slots.index(0x98a4)}]&255u)>6u)) {reject}")
    if kind == "reserve":
        emit(f"if ((uint16_t)(first+w[{slots.index(0xa1)}]-512u)>=w[{slots.index(0xa3)}]) {reject}")
    if kind == "word_copy":
        emit(f"if (w[{slots.index(PROBE_D+14)}]!=32766u || "
             f"(w[{slots.index(PROBE_D+16)}]&255u)!=126u) {reject}")
    if kind in ("repeat", "recording"):
        # DBR=$7E: $4212 is a WRAM input here, not a hardware status port.
        if kind == "repeat":
            emit(f"if (w[{slots.index(0x4212)}]&1u) {reject}")
        pointer = slots.index(PROBE_D+133)
        emit(f"if ((w[{pointer+1}]&255u)!=126u || "
             f"(w[{pointer}]!=12288u && w[{pointer}]!=32766u)) {reject}")
    actor = shared and kind == "actor_group"
    if actor:
        emit("(void)data;")
    emit("uint8_t *p=(uint8_t*)w;")
    emit(f"uint16_t a={'first' if saved else PROBE_D-frame-caller_frame}, x=second, y=third;")
    emit("uint32_t t=0, b=0, j=0;")
    emit("uint16_t c=out[2]&1u, z=(out[2]>>1)&1u, v=(out[2]>>6)&1u, n=(out[2]>>7)&1u;")
    emit("(void)first; (void)p; (void)t; (void)b; (void)j;")
    if frame:
        emit("c=1; v=0; n=a>>15; z=!a;")
    elif not leaf.bare:
        emit("c=0;")
    branches = {"BEQ":"z", "BNE":"!z", "BCC":"!c", "BCS":"c", "BPL":"!n",
                "BMI":"n", "BVC":"!v", "BVS":"v", "BRA":"1", "JMP":"1"}
    edges = {pc: (pc+2+val if mode == "rel8" else (pc & 0xff0000)+val)
             for pc, op, mode, val in code if op in branches}
    targets = set(edges.values())
    if kind == "save_init" and edges:
        raise UnsupportedLeaf("branch across deferred save fill")
    if any(dest <= pc for pc, dest in edges.items()):
        # A clear traverses all 224 words, last to first.
        # A failed run skips all indices checked through its first occupied
        # element. Allow two passes for the search and the final reservation.
        fuel = {"palette_clear":224, "save_sum":1328, "save_xor":664, "color_ticks":244,
                "character_run":178, "record_run":360}.get(kind,128)
        emit(f"uint16_t fuel={fuel};")
    if kind == "bits":
        if calls.image[0x4562f:0x45637] != bytes(1 << i for i in range(8)):
            raise UnsupportedLeaf("unproven bit masks")
    product = None
    gates = {pc for pc, op, _, _ in code if op == "CPX" and index_width_gate(calls.image, pc)}
    shapes = flow_shapes(code, edges, gates, word_stack=actor)
    if fragmented and leaf.frameless and any(
            shapes[pc] != (False,()) for pc in leaf.exits):
        raise UnsupportedLeaf("mixed exit ABI")
    for i, (pc, op, mode, val) in enumerate(code):
        if pc in targets:
            emit(f"L{pc:x}: ;")
        short, stack = shapes[pc]
        if op in branches:
            dest = edges[pc]
            guard = f"if (!fuel--) {reject} " if dest <= pc else ""
            emit(f"if ({branches[op]}) {{ {guard}goto L{dest:x}; }}")
            continue
        if op in ("JSR", "JSL"):
            target = calls.edges[leaf.start][pc]
            if shared:
                if short or (stack and not actor) or target not in helpers:
                    raise UnsupportedLeaf("shared call ABI")
                emit("{ uint16_t h[]={0,0,c|(z<<1)|(v<<6)|(n<<7)};")
                emit(f"a={helpers[target]}(a,x,y,h,w,data);")
                emit(f"if (h[2]&256u) {reject}")
                emit("x=h[0]; y=h[1]; c=h[2]&1; z=(h[2]>>1)&1; v=(h[2]>>6)&1; n=h[2]>>7; }")
                continue
            abi, args = helpers[target]
            if short != (abi in ("countdown","clear5","fill")) or product is not None:
                raise UnsupportedLeaf("window call width or stack")
            if abi == "fill":
                if kind != "save_init":
                    raise UnsupportedLeaf("unbound fill")
                indirect(emit,index,PROBE_D-frame+14,True)
                emit(f"if (j!=0x306000u+start || (a&255u) || x!={record}u) {reject}")
                # Only the final header copy can observe the cleared
                # record. Defer both writes until all spans are proven.
                emit("y=65535u; n=1; z=0;")
                continue
            if abi == "clear5":
                if kind != "unlink" or [row[1] for row in code[i+1:i+3]] != ["JMP","REP"] or (
                        edges.get(code[i+1][0]) != code[i+2][0] or code[i+2][3] != 32):
                    raise UnsupportedLeaf("unproven packed clear exit")
                emit(f"if (x<0x99ceu || x>0x99ceu+5u*95u) {reject}")
                emit(f"for (unsigned k=16;k<=20;++k) p[{index[0x99ce]}u+x-0x99ceu+k]=0;")
                continue
            if target in nested:
                if nested[target].kind == "stats" and code[i+1][1:] != ("REP","imm8",32):
                    # Only a full-width index load may intervene before normalization.
                    if (code[i+1][1:3] != ("LDY","dp") or code[i+2][1:] != ("REP","imm8",32)
                            or code[i+1][0] in targets):
                        raise UnsupportedLeaf("unproven M8 helper exit")
                size = sum(span*rows//2 for _, _, _, span, rows in nested[target].columns)
                emit_nested(emit, target, args, slots, size, PROBE_D-frame, reject)
                continue
            if abi == "copy":
                if kind == "save_init":
                    if i != len(code)-2:
                        raise UnsupportedLeaf("nonterminal header write")
                    indirect(emit,index,PROBE_D-frame+14,True)
                    emit(f"if (j!=0x306000u+start || a!=length) {reject}")
                    indirect(emit,index,PROBE_D-frame+18,True)
                    emit(f"if (j!=0xef0591u) {reject}")
                    emit(f"for (unsigned k=0;k<{record};++k) save[start+k]=k<a ? header[k] : 0;")
                    emit("a=header[0]; y=65535u; n=1; z=0;")
                    continue
                # No SRAM writes before the last fallible operation. The
                # copy must fall straight through to a balanced return.
                if kind == "save_copy" and (i != len(code)-2 or edges):
                    raise UnsupportedLeaf("nonterminal SRAM copy")
                emit_transfer(emit, index, windows, frame, reject, kind)
                continue
            if abi == "strlen":
                if kind == "save_init":
                    indirect(emit,index,PROBE_D-frame+14,True)
                    emit(f"if (j!=0xef0591u) {reject}")
                    emit("uint16_t length=0; while (length<24u && header[length]) ++length;")
                    emit(f"if (!length || length==24u) {reject}")
                    emit("x&=255u; y=a=length; n=z=0;")
                    continue
                if kind != "append":
                    raise UnsupportedLeaf("unbound string pointer")
                indirect(emit,index,PROBE_D-frame+14,True)
                emit(f"if (j!=0x7e3100u) {reject}")
                emit(f"y=0; while (y<16u && p[{index[0x3100]}+y]) ++y;")
                emit(f"if (y>=16u) {reject}")
                emit("x&=255u; a=y; n=0; z=!a;")
                continue
            if abi == "countdown":
                control, timer = (slots.index(v) for v in args)
                emit(f"if (!(w[{control}]&16384u) || w[{timer}]==1u) {reject}")
                emit(f"a=16384; n=--w[{timer}]>>15; z=0;")
                continue
            if abi == "signed":
                if kind == "tail_select":
                    emit("x=a; a=w[0]&255u; if (a&128u) a|=65280u;")
                    continue
                emit(f"if (a>=8u) {reject}")
                emit(f"x=a; a=p[{index[0x88e4]}+a];")
                emit("z=a<128u; n=!z; if (n) a|=65280u;")
                continue
            if abi == "count":
                emit("{ uint16_t seen=0, node=a;")
                emit("while (node!=65535u) {")
                emit(f"if (node>=8u || (seen & (1u<<node))) {reject}")
                emit(f"seen|=1u<<node; node=w[{slots.index(args[0])}+node]; }} }}")
                if tuple(slots[slots.index(args[0]):][:8]) != args[:8]:
                    raise UnsupportedLeaf("noncontiguous chain bindings")
            if abi == "pointer":
                selector = slots.index(0x8958)
                emit(f"if (w[{slots.index(0x88e0)}]!=65535u && w[{selector}]>=8u) {reject}")
            gather = "".join(f", w[{slots.index(addr)}]" for addr in args)
            emit(f"{{ uint16_t h[] = {{{PROBE_D-frame},0,c|(z<<1)|(v<<6)|(n<<7){gather}}};")
            emit(f"a=leaf_{target:06x}(a,x,y,h);")
            if abi in ("recording","poll"):
                emit(f"if (h[2]&256u) {reject}")
            if abi == "pointer":
                emit(f"if (a==65535u) {reject}")
            emit("x=h[0]; y=h[1]; c=h[2]&1; z=(h[2]>>1)&1; v=(h[2]>>6)&1; n=h[2]>>7;")
            for idx, addr in enumerate(args, 3):
                emit(f"w[{slots.index(addr)}]=h[{idx}];")
            emit("}")
            continue
        if (op in ("REP","SEP") and val == 32) or (op == "REP" and val == 48):
            short = op == "SEP"
            continue
        if op == "NOP":
            continue
        if op == "PHB":
            emit(f"uint16_t saved_{pc:x}=126u;")
            continue
        if op == "XBA":
            emit("a=(a>>8)|(a<<8); n=(a>>7)&1; z=!(a&255u);")
            continue
        if op == "TDC" and kind == "save_load" and not short:
            emit(f"a={PROBE_D-frame}; n=z=0;")
            continue
        if op in ("CLC","SEC"):
            emit(f"c={int(op == 'SEC')};")
            continue
        if op in ("PLD","RTL","RTS"):
            if (i != len(code)-1 and (not leaf.frameless or op != leaf.ret)) or stack or product is not None:
                raise UnsupportedLeaf("unbalanced return")
            if op == "PLD":
                emit("n=z=0;")
            if not (shared and private):
                emit(f"for (unsigned i=0; i<{count}; ++i) out[i+3]=w[i];")
            emit("out[0]=x; out[1]=y; out[2]=c|(z<<1)|(v<<6)|(n<<7);")
            emit("return a;")
            continue
        reg = op[-1].lower() if op in ("LDX","LDY","STX","STY","CPX","CPY","TAX","TAY",
                                        "TXY","TYX","INX","INY","DEX","DEY","PLX","PLY") else "a"
        width = 8 if short and reg == "a" else 16
        mask, sign = (1 << width)-1, 1 << (width-1)
        value = f"({reg}&{mask}u)"
        if actor and mode in ("absx","absy","abslx"):
            plan.operand(emit, index, op, mode, val, width, reject)
        elif shared and mode in ("absx", "abslx"):
            if op not in ("LDA", "LDY", "ADC", "SBC") or width != 16:
                raise UnsupportedLeaf("shared indexed access must be a word read")
            plan.indexed_read(emit, mode, val, reject)
        elif kind == "color_ticks" and mode == "dpind" and width == 16 and val in (18,20,22):
            indirect(emit,index,PROBE_D-frame+val,False)
            emit(f"if ((j&1u) || j<898u) {reject}")
            emit(f"if (j<=1024u) j=j-898u+{index[0x382]}u;")
            emit(f"else if (j>=0xb082u && j<0xb202u) j=j-0xb082u+{index[0xb082]}u;")
            emit("else "+reject)
            if op != "STA":
                emit("b=p[j]|(p[j+1]<<8);")
        elif kind in ("blend","gradient") and mode in ("dpind","dpindl","abslx") and width == 16:
            if mode == "abslx":
                if not 0x7f7900 <= val <= 0x7f7e00 or val%256:
                    raise UnsupportedLeaf("unknown component base")
                emit(f"if (x>190u) {reject}")
                emit(f"j={index[val-0x7e0000]}u+x;")
            elif mode == "dpind" and val == 18:
                indirect(emit,index,PROBE_D-frame+val,False)
                emit(f"if (j<576u || j>766u) {reject}")
                emit(f"j=j-576u+{index[576]}u;")
            elif mode == "dpindl" and val == 6:
                indirect(emit,index,PROBE_D-frame+val,True)
                bases = (0x17800,) if kind == "gradient" else (0x17c00,0x17d00,0x17e00)
                for k,base in enumerate(bases):
                    start = base+0x7e0000
                    emit(("else " if k else "")+f"if (j>={start}u && j<={start+190}u) "
                         f"j=j-{start}u+{index[base]}u;")
                emit("else "+reject)
            else:
                raise UnsupportedLeaf("unbound component pointer")
            if op != "STA":
                emit("b=p[j]|(p[j+1]<<8);")
        elif kind in ("measure","append") and mode == "dpindl" and val == 6 and op == "LDA" and width == 16:
            indirect(emit,index,PROBE_D-frame+6,True)
            end = 16 if kind == "measure" else 15
            emit(f"if (j<0x7e3000u || j>0x7e3000u+{end}u) {reject}")
            emit(f"j=j-0x7e3000u+{index[0x3000]}u; b=p[j]|(p[j+1]<<8);")
        elif kind == "measure" and mode == "absl" and val in (0xc3f054,0xc3f056) and op == "LDA" and width == 16:
            emit(f"b=out[{3+count+(val-0xc3f054)//2}];")
        elif kind == "measure" and mode in ("dpindl","dpindly") and val == 10 and op == "LDA" and width == 16:
            indirect(emit,index,PROBE_D-frame+10,True)
            if mode == "dpindly":
                emit("j+=y;")
            emit("{")
            emit(f"uint16_t *table=out+{count+3}; unsigned k;")
            emit("for (k=0;k<4;++k) {")
            emit("    uint32_t base=0xc3f054u+k*12u;")
            emit("    if (j==base || j==base+2) { b=table[k*2+(j-base)/2]; break; }")
            emit("    base=table[k*2]|((table[k*2+1]&255u)<<16);")
            emit("    if (j>=base && j<base+128) {")
            emit("        uint8_t *src=(uint8_t*)(table+8+65*k)+(j-base);")
            emit("        b=src[0]|(src[1]<<8); break; }")
            emit("}")
            emit(f"if (k==4) {reject}")
            emit("}")
        elif kind in ("save_sum","save_xor") and mode == "dpindl" and op == "LDA" and val == 6 and width == 16:
            ptr = index[PROBE_D-frame+6]
            if index[PROBE_D-frame+8] != ptr+2:
                raise UnsupportedLeaf("split SRAM pointer")
            emit(f"j=p[{ptr}]|(p[{ptr+1}]<<8);")
            emit(f"if (p[{ptr+2}]!=48u || j<0x6000u || j>=0x7fffu) {reject}")
            emit("j-=0x6000u; b=save[j]|(save[j+1]<<8);")
        elif mode == "absx" and kind == "save_load" and val == 0 and op == "STA" and width == 16:
            emit(f"if (x!={PROBE_D-frame+24}u) {reject}")
            emit(f"j={index[PROBE_D-frame+24]};")
        elif mode == "dpindly" and kind == "word_copy" and op == "LDA" and val == 14 and width == 16:
            emit(f"if (y>62u) {reject}")
            emit(f"j={index[0x7ffe]}u+y; b=p[j]|(p[j+1]<<8);")
        elif mode == "dpindl" and kind == "recording" and op == "STA" and val == 133 and width == 16:
            emit(f"j=w[{pointer}];")
            emit(f"if (j>=12288u && j<=12292u) j=j-12288u+{index[0x3000]}u;")
            emit(f"else if (j>=32766u && j<=32770u) j=j-32766u+{index[0x7ffe]}u;")
            emit("else "+reject)
        elif mode == "dpx" and kind == "repeat" and 101 <= val <= 119 and width == 16:
            emit(f"if (x!=0 && x!=2) {reject}")
            emit(f"j=x+{index[PROBE_D+val]}u;")
            emit("b=p[j]|(p[j+1]<<8);")
        elif mode == "absl" and kind == "repeat" and op == "LDA" and val == 0x7e436c:
            emit(f"b=w[{slots.index(0x436c)}];")
        elif mode in ("absx","absy","dp","abs"):
            if mode in ("absx","absy"):
                emit(f"j={mode[-1]}+{val}u;")
                for k, (base, size) in enumerate(windows):
                    emit(("else " if k else "")+f"if (j>={base}u && j<={base+size-width//8}u) "
                         f"j=j-{base}u+{index[base]}u;")
                if not windows:
                    raise UnsupportedLeaf("missing indexed window")
                emit("else "+reject)
            else:
                pos = val if mode == "abs" else PROBE_D-frame+val-(caller_frame if shared else 0)
                if pos not in index or (width == 16 and index.get(pos+1) != index[pos]+1):
                    raise UnsupportedLeaf("unbound window word")
                emit(f"j={index[pos]};")
            if op not in ("STA","STX","STY","STZ"):
                emit("b=p[j];" if width == 8 else "b=p[j]|(p[j+1]<<8);")
        elif mode in ("immm","immx"):
            emit(f"b={val}u;")
        elif mode == "abslx" and plan.columns and op in ("LDA", "AND"):
            offset = 2*(3+count)
            for base, stride, start, span, rows in plan.columns:
                if val == base:
                    if width == 16:
                        if kind == "sprite_budget" and val == 0xd59589:
                            emit(f"if (x>32u*94u+28u || x%94u!=28u) {reject}")
                            emit(f"b=out[{offset//2}+x/94u];")
                            break
                        if kind == "eligible":
                            emit(f"if (x>=768u || x%12u!=2u) {reject}")
                            emit(f"b=out[{3+count}+x/12u];")
                            break
                        if start or span != stride or not 2 <= span:
                            raise UnsupportedLeaf("partial word column")
                        emit(f"if (x>{stride*rows-2}u) {reject}")
                        emit(f"b=((uint8_t*)out)[{offset}u+x]|(((uint8_t*)out)[{offset+1}u+x]<<8);")
                        break
                    emit(f"j=x%{stride}u;")
                    test = f"j<{start}u || " if start else ""
                    emit(f"if (x>={stride*rows}u || {test}j>={start+span}u) {reject}")
                    emit(f"b=((uint8_t*)out)[{offset}u+(x/{stride}u)*{span}u+j-{start}u];")
                    break
                offset += span*rows
            else:
                raise UnsupportedLeaf("unknown read-only column")
        elif mode == "abslx" and kind == "bits" and val == 0xc4562f and op == "LDA" and short:
            emit(f"if (x>=8u) {reject}")
            emit("b=1u<<x;")
        elif mode == "absl" and kind == "multiply" and not short and not edges:
            if op == "STA" and val == 0x4202 and product is None:
                emit("uint16_t product=(a&255u)*(a>>8);")
                product = i
                continue
            if (op != "ADC" or val != 0x4216 or product is None
                    or [r[1:3] for r in code[product+1:i]] != [("LDA","abs"), ("NOP","imp"), ("CLC","imp")]):
                raise UnsupportedLeaf("unproven multiplier delay")
            emit("b=product;")
            product = None
        elif mode != "imp":
            raise UnsupportedLeaf("unsupported window operand")
        store = op in ("STA","STX","STY","STZ")
        update = op in ("INC","DEC","ROL","LSR") and mode != "imp"
        if store:
            emit("t=0;" if op == "STZ" else f"t={reg};")
        elif op in ("LDA","LDX","LDY"):
            emit("t=b;")
        elif op in ("TAX","TAY","TXA","TYA","TXY","TYX"):
            emit(f"t={op[1].lower()};")
        elif op in ("INC","DEC","INX","INY","DEX","DEY"):
            emit(f"t={'b' if update else reg}{'+' if op.startswith('I') else '-'}1u;")
        elif op in ("AND","ORA","EOR"):
            emit("t=a"+{"AND":"&","ORA":"|","EOR":"^"}[op]+"b;")
        elif op in ("LSR","ASL") and mode == "imp":
            emit(f"c=({value}>>{width-1}); t=a<<1;" if op == "ASL" else f"c=a&1; t={value}>>1;")
        elif op == "ROR" and mode == "imp":
            emit(f"t=({value}>>1)|(c<<{width-1}); c=a&1;")
        elif op == "ROL" and update:
            emit(f"t=(b<<1)|c; c=b>>{width-1};")
        elif op == "LSR" and update:
            emit("c=b&1; t=b>>1;")
        elif op in ("ADC","SBC"):
            if op == "SBC":
                emit(f"b^={mask}u;")
            emit(f"t={value}+b+c; c=t>>{width}; v=(~(a^b)&(a^t)&{sign}u)!=0;")
        elif op in ("CMP","CPX","CPY"):
            emit(f"t={value}-b; c={value}>=b;")
        elif actor and op in ("PHX", "PHY"):
            emit(f"uint16_t saved_{pc:x}={op[-1].lower()};")
            continue
        elif op == "PHA" and not short:
            emit(f"uint16_t saved_{pc:x}=a;")
            continue
        elif op in ("PLX","PLY","PLA") and stack:
            emit(f"t=saved_{stack[-1]:x};")
        else:
            raise UnsupportedLeaf("unsupported window instruction")
        if store or update:
            emit("p[j]=t;" if width == 8 else "p[j]=t; p[j+1]=t>>8;")
        if not store:
            emit(f"t&={mask}u; n=t>>{width-1}; z=!t;")
            if not update and op not in ("CMP","CPX","CPY"):
                emit("a=(a&65280u)|t;" if width == 8 else f"{reg}=t;")
    name = f"rule_{leaf.start:06x}"
    body = "".join(definitions.values()).replace("leaf_", name+"_helper_")
    signature = leaf.signature.replace("leaf_", "rule_")
    if private:
        signature = "static "+signature
        if shared:
            signature = signature[:-1]+", uint16_t *w, const uint16_t *data)"
    text = "\n".join("    "+s for s in lines).replace("leaf_", name+"_helper_")
    if fragmented and leaf.frameless:
        short = False  # The final instruction in address order need not be a return.
    return plan, short, body+signature+"\n{\n"+text+"\n}\n"
