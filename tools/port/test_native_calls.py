"""Synthetic HiROM call graphs. No game inputs, emulators or ARM tools."""
from ctypes import CDLL, POINTER, c_uint16
from hashlib import sha256
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tools.disasm.hirom import offset, trace
from tools.port import action_contracts, action_returns, actor_alloc, actor_lists, field_contracts, palette_contracts, engineering_rules as rules
from tools.port import cell_contracts, math_contracts, poll_contracts, queue_contracts, spawn_contracts
from tools.port import sprite_contracts, stream_contracts, terrain_contracts
from tools.port import record_contracts as records
from tools.port import record_open
from tools.port import stride_contracts as strides
from tools.port import window_calls as windows
from tools.port.native_calls import CallGraph
from tools.port.native_leaf import UnsupportedLeaf, index_width_gate
from tools.port.routine_probe import ProbeError
from tools.port.snes_to_gba import assemble, plan


def program(*bodies):
    image = bytearray(65536)
    image[0x100:0x105] = bytes.fromhex("22 10 01 c0 6b")
    for i, body in enumerate(bodies):
        pc = 0x110 + i*32
        data = bytes.fromhex(body)
        image[pc:pc+len(data)] = data
    return bytes(image), trace(image, [(0xc00100, 0)], {})


class NativeCalls(TestCase):
    def test_cell_writer_counts_across_eight_cell_boundary(self):
        plan = cell_contracts.CellPlan("cell_alloc", tuple(range(0x4a00,0x4a58,2)), False, False, 0, ())
        data = bytearray([1]*88)
        data[7:9] = bytes(2)
        words = tuple(int.from_bytes(data[i:i+2], "little") for i in range(0,88,2))
        self.assertEqual(plan.visits(3, 2, words), 4)
        self.assertEqual(plan.visits(4, 2, words), 0)
        self.assertEqual(plan.visits(5, 2, words), 0)
        self.assertEqual(plan.visits(1, 2, words), 2)

    def test_spawn_header_extent_and_missing_shapes(self):
        with self.assertRaises(UnsupportedLeaf):
            spawn_contracts.read(bytes(65540), 0xc0ffff, 2)
        with self.assertRaises(UnsupportedLeaf):
            spawn_contracts.shapes(bytes.fromhex("04 00 c0 00")+bytes(10), 0xc00000, 1)
        with self.assertRaises(UnsupportedLeaf):
            spawn_contracts.shapes(bytes.fromhex("04 00 c0 00")+bytes(9), 0xc00000, 1)

    def test_conditional_field_bindings_reject_changed_jump(self):
        ops = [("LDA","abs",0x3fcf), ("AND","immm",255), ("BNE","rel8",3),
               ("JMP","abs",0x121), ("LDX","immx",32), ("JMP","abs",0x124),
               ("LDX","immx",0), ("LDA","immm",0), ("STA","dp",46), ("RTL","imp",0)]
        code = tuple((0xc00110+offset, *op) for offset,op in
                     zip((0,3,6,8,11,14,17,20,23,25), ops))
        rule = rules.field_branch(0xc00110, code)
        self.assertEqual(rule.words, ((0x3fcf,False), (rules.PROBE_D+46,False)))
        self.assertIsNone(rule.local_answer())
        self.assertIsNone(rules.field_branch(0xc00110, code[:3]+((0xc00118,"JMP","abs",0x122),)+code[4:]))
        self.assertEqual(rule.sample(0, 0, 0, (0xabcd,0))[2][0], 0xab00)
        self.assertEqual(rule.sample(512, 0, 0, (0xab00,0))[2][0], 0xab01)

    def test_clear_indexed_words_requires_four_distinct_bound_stores(self):
        slots = tuple((i,True) for i in (0x3000,0x3100,0x3200,0x3300))
        code = tuple((0xc00110+3*i,"STZ","absx",pos) for i,(pos,_) in enumerate(slots))
        rule = rules.Rule(0xc00110, "RTL", False, code+((0xc0011c,"RTL","imp",0),), slots, index="x")
        self.assertEqual(rule.local_answer(), dict(a="a",x="x",y="y",p="p",w0="0",w1="0",w2="0",w3="0"))
        self.assertIsNone(rules.register_summary(rule, tuple(i[1:] for i in code)))

    def compile_probe(self, body):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        so = Path(tmp.name)/"probe.so"
        run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-x", "c", "-o", so, "-"],
            input="#include <stdint.h>\n"+body, text=True, check=True)
        call = CDLL(str(so)).test
        call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
        call.restype = c_uint16
        return call

    def test_byte_divide_zero_and_signed_word_pair(self):
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        for kind, result in (("divide8", 0x12ff), ("remainder8", 0x1234)):
            call = self.compile_probe(math_contracts.emit(SimpleNamespace(kind=kind), sig))
            out = (c_uint16*6)(rules.PROBE_D, 0xbeef, 0x41, 0, 0, 0)
            self.assertEqual(call(0x1234, 2, 0, out), result)
            self.assertEqual(list(out), [2, 0x34, 0x41 | (result & 128), 0x34, 0, 0])
        call = self.compile_probe(math_contracts.emit(SimpleNamespace(kind="scale_pair"), sig))
        for flag in (0x100, 1):
            out = (c_uint16*10)(rules.PROBE_D, 0xbeef, 0, flag, 4, 0x8001)
            self.assertEqual(call(0, 0x1234, 0x5678, out), 0xc000 if flag == 1 else 0x8001)
            self.assertEqual(out[:3], [0x34, 255, 0] if flag == 1 else [0x1234, 0x5678, 1])
            self.assertEqual(out[6:8], [0x8002, 0xc000] if flag == 1 else [4, 0x8001])
            self.assertEqual(out[6:8], out[8:10])

    def test_release_guard_and_middle_unlink(self):
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        plan = actor_lists.ListPlan("remove_actor", actor_lists.SLOTS, False, True, 4480, ())
        call = self.compile_probe(actor_lists.emit(plan, sig, None))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)
        def slot(addr):
            return 3+plan.slots.index(addr)

        words[slot(0xa50)] = 4
        words[slot(0xaa2)] = 2
        words[slot(0xaa0)] = 6
        words[slot(0xa52)] = 10
        words[slot(0xa54)] = 14
        words[slot(0xadc)] = 8
        words[slot(0x1262)] = 8
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(17, 2, 15, out), 65535)
        self.assertEqual(list(out), words)
        out[slot(0x1262)] = 65535
        self.assertEqual(call(17, 2, 15, out), 17)
        self.assertEqual([out[slot(v)] for v in (0xa64, 0xaa2, 0xaa0, 0xa52, 0xa54, 0x1262)],
                         [65535, 6, 10, 2, 8, 14])

    def test_sprite_pointer_extent_and_collision_index(self):
        plan = field_contracts.FieldPlan("sprite_header", (), False, False, 16, (), 0xc00000)
        self.assertEqual(plan.constants(bytes.fromhex("04 00 c0 00 01 23 45")), (4, 192, 0x2301, 0x45))
        with self.assertRaises(UnsupportedLeaf):
            plan.constants(bytes.fromhex("05 00 c0 00 01 23 45"))
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        plan = field_contracts.layout(field_contracts.COLLISION, None)
        call = self.compile_probe(field_contracts.emit(plan, sig, None))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0xaaaa]*len(plan.slots)
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(0, 0, 23, out), 65535)
        self.assertEqual(list(out), words)

    def test_shared_map_child_rebases_scratch_and_rejects_atomically(self):
        t = terrain_contracts
        # Each routine pushes its own two-byte DP frame. The caller stores A
        # before the callee stores X and attempts the checked map word load.
        frame = "c2 31 0b 48 7b 69 fe ff 5b 68 "
        outer = frame+"85 00 20 30 01 2b 6b"
        inner = frame+"86 00 bd 00 e0 2b 60"
        image, graph = program(outer, inner)
        image += bytes(0x200e0-len(image))
        root, child = 0xc00110, 0xc00130
        bodies = {pc: (len(data), deps, sha256(data).hexdigest())
                  for pc, deps, data in ((root, (child,), bytes.fromhex(outer)),
                                         (child, (), bytes.fromhex(inner)))}
        with patch.dict(t.BODIES, bodies), patch.object(t, "MOVE", root):
            def build(rom, deps):
                return t.compile_tree(CallGraph(rom, graph.insns), root, bodies[root][0], deps)

            with self.assertRaisesRegex(UnsupportedLeaf, "dependency"):
                build(image, ())
            with self.assertRaisesRegex(UnsupportedLeaf, "changed"):
                build(image[:0x13c]+b"\x01"+image[0x13d:], (child,))
            _, _, plan, body = build(image, (child,))
        call = self.compile_probe(body.replace("rule_c00110", "test"))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)
        words[-2:] = [0x3400, 0x12]
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(17, 4096, 42, out), 65535)
        self.assertEqual(list(out), words)
        self.assertEqual(call(17, 4095, 42, out), 0x1234)
        self.assertEqual(out[:3], [4095, 42, 1])
        self.assertEqual([out[3+plan.slots.index(rules.PROBE_D-i)] for i in (2,4)], [17,4095])
        self.assertEqual(out[-2:], words[-2:])

    def test_terrain_columns_and_actor_direction_coverage(self):
        t = terrain_contracts
        plan = t.TerrainPlan("terrain", t.SLOTS, False, False, t.ACTORS*8*16, (), entry=t.FACING)
        self.assertEqual(len(set(plan.slots)), len(plan.slots))
        with self.assertRaises(UnsupportedLeaf):
            plan.constants(bytes(0x42aeb+2*t.SHAPES-1))
        with self.assertRaises(UnsupportedLeaf):
            plan.indexed_read(lambda line: None, "abslx", 0xc42a20, "reject")
        pairs = set()
        for row in range(plan.cases//16):
            _, _, w = plan.sample(row*16, 0, 0, [0]*len(plan.slots))
            actor = row % t.ACTORS
            self.assertLess(w[plan.mutable+actor], t.SHAPES)
            pairs.add((actor, w[plan.slots.index(rules.PROBE_D+14)]))
        self.assertEqual(len(pairs), t.ACTORS*8)

    def test_action_pop_uses_full_bank_word_and_rejects_late_stop(self):
        t = action_returns
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        plan = t.ReturnPlan("action_return", t.SLOTS, False, True, 4480, (), entry=t.LONG)
        call = self.compile_probe(t.emit(plan, sig, None))
        def slot(addr):
            return 3+plan.slots.index(addr)

        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)
        words[slot(rules.PROBE_D+132)] = 0x3000
        words[slot(0x12e6)] = 16
        words[slot(0x300c):slot(0x3010)+1] = [0x3400, 0x7812, 0x56]
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(22, 33, 44, out), 0x1234)
        self.assertEqual(out[:3], [0, 0x1234, 0x41])
        self.assertEqual(out[slot(rules.PROBE_D+130)], 0x5678)
        self.assertEqual(out[slot(0x12e6)], 13)
        # Recycling the only node succeeds, but no active actor can be unlinked.
        words[slot(0x12e6)] = 0
        words[slot(0x125a)] = words[slot(0xa50)] = 65535
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(22, 33, 44, out), 65535)
        self.assertEqual(list(out), words)

    def test_successor_recycles_next_not_current(self):
        t = action_returns
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        plan = t.ReturnPlan("action_return", t.SLOTS, False, True, 3360, (), entry=t.NEXT)
        call = self.compile_probe(t.emit(plan, sig, None))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)
        pos = 3+plan.slots.index(0x125a)
        words[pos:pos+2] = [2, 65535]
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(22, 33, 44, out), 0)
        self.assertEqual(out[:3], [0, 44, 1])
        self.assertEqual(out[pos:pos+2], [65535, 0])
        self.assertEqual(out[3+plan.slots.index(0xa54)], 2)
        self.assertEqual(out[3+plan.slots.index(0x1374)], 65535)

    def test_color_ticks_bound_all_channels_without_overwriting_divisor(self):
        slots = tuple(range(0xaef4, 0xb382, 2))
        plan = windows.Plan("color_ticks", slots, False, False, 1024, ())
        for row in range(64):
            _, _, w = plan.sample(16*row+1, 0, 0, [65535]*len(slots))
            divisor = w[slots.index(0xb37c)]
            self.assertEqual(divisor, (1,2,17,32767)[row//16])
            for group in range(4):
                self.assertEqual(w[group], (row>>group)&1)
                for base in (0xb082, 0xb202):
                    i = slots.index(base)+48*group
                    self.assertEqual(w[i:i+45], (divisor-1,)*45)

    def test_five_byte_release_needs_both_terminators_before_publication(self):
        plan = field_contracts.layout(field_contracts.RELEASE, None)
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        call = self.compile_probe(field_contracts.emit(plan, sig, None))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)
        words[-4] = 0x80  # bit seven in byte 890
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(0x467e+886, 4, 5, out), 65535)
        self.assertEqual(list(out), words)
        out[-2] = 0x8000
        self.assertEqual(call(0x467e+886, 4, 5, out), 2)
        self.assertEqual(out[:3], [0x49fd, 128, 1])
        self.assertEqual(out[-7:], [0]+[65535]*5+[0])

    def test_nested_division_requires_sign_rotation(self):
        ops = [("LDA","dp",8), ("STA","abs",0xb4), ("JSL","absl",0xc0917c),
               ("ROL","abs",0xb4), ("SBC","dp",12)]
        self.assertEqual(windows.nested_helpers(ops), {"divide"})
        self.assertNotIn("divide", windows.nested_helpers(ops[:3]+ops[4:]))
        self.assertNotIn("divide", windows.nested_helpers(ops+[ops[2]]))

    def test_actor_pushes_survive_calls_and_guard_columns_separately(self):
        # Three live words across a helper that overwrites X and Y.
        # Only the first of two adjacent columns may be indexed.
        root, child = 0xc00110, 0xc00130
        main = bytes.fromhex("48 5a da 20 30 01 68 7a fa 6b")
        sub = bytes.fromhex("9d 62 0a a2 04 00 a0 02 00 60")
        image, graph = program(main.hex(), sub.hex())
        bodies = {pc: (len(data), deps, (sha256(data).hexdigest(),))
                  for pc, data, deps in ((root, main, (child,)), (child, sub, ()))}
        with patch.dict(actor_alloc.BODIES, bodies), patch.object(actor_alloc, "CREATE", root):
            def build(rom, deps):
                return actor_alloc.compile_tree(CallGraph(rom, graph.insns), root, len(main), deps)
            with self.assertRaisesRegex(UnsupportedLeaf, "inventory"):
                build(image, ())
            with self.assertRaises(UnsupportedLeaf):
                build(image[:0x134]+b"\x01"+image[0x135:], (child,))
            _, _, plan, body = build(image, (child,))
        call = self.compile_probe(body.replace("rule_c00110", "test"))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)
        out = (c_uint16*len(words))(*words)
        for x in (1, 59, 60):
            self.assertEqual(call(21, x, 42, out), 65535)
            self.assertEqual(list(out), words)
        self.assertEqual(call(21, 58, 42, out), 58)
        self.assertEqual(out[:3], [21, 42, 65])
        self.assertEqual(out[-1], 21)

    def test_stack_shape_rejects_unbalanced_index_push_at_join(self):
        code = [(1,"BNE","rel8",1), (3,"PHY","imp",0), (4,"RTL","imp",0)]
        with self.assertRaisesRegex(UnsupportedLeaf, "stack join"):
            windows.flow_shapes(code, {1:4}, word_stack=True)
        with self.assertRaisesRegex(UnsupportedLeaf, "unsupported push"):
            windows.flow_shapes([(i,"PHX","imp",0) for i in range(4)], {}, word_stack=True)

    def test_owner_wildcard_is_word_not_low_byte(self):
        plan = field_contracts.layout(field_contracts.REASSIGN, None)
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        call = self.compile_probe(field_contracts.emit(plan, sig, None))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0x8081]*len(plan.slots)
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(1, 0x4567, 0, out), 1)
        self.assertEqual(out[-2], 0x8067)
        self.assertEqual(call(0x8000, 0x4567, 0, out), 0x4567)
        self.assertEqual(out[-45:-1], [0x6767]*44)
        self.assertEqual(out[-1], 0x8081)

    def test_record_blit_checks_both_rows_before_first_store(self):
        plan = field_contracts.layout(field_contracts.BLIT, None)
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        call = self.compile_probe(field_contracts.emit(plan, sig, None))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)+[0x0189]*88
        words[16:19] = [0x3000, 126, 1]
        words[19:24] = [1, 0x0403, 0x0605, 0x0900, 0x0b0a]
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(887, 80, 16, out), 65535)
        self.assertEqual(list(out), words)
        self.assertEqual(call(886, 80, 16, out), 1)
        self.assertEqual(out[:3], [896, 2, 1])
        self.assertEqual(out[-94:-88], [0x8901, 0x0413, 0x0605, 0x1989, 0x0b0a, 0])
        self.assertEqual(out[-88:], words[-88:])

    def test_indexed_actor_removal_restores_carry_on_unreachable_actor(self):
        plan = actor_lists.ListPlan("remove_index", actor_lists.SLOTS, False, True, 4480, ())
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        call = self.compile_probe(actor_lists.emit(plan, sig, None))
        words = [rules.PROBE_D, 0xbeef, 0xc3]+[0]*len(plan.slots)
        out = (c_uint16*len(words))(*words)
        self.assertEqual(call(29, 2, 3, out), 65535)
        self.assertEqual(list(out), words)
        out[3+plan.slots.index(0xa62)+29] = 65535
        self.assertEqual(call(29, 2, 3, out), 58)
        self.assertEqual(out[:3], [58, 3, 64])

    def test_palette_scale_join_and_signed_steps(self):
        s = palette_contracts
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        for address in s.SPANS:
            plan = s.layout(address)
            with TemporaryDirectory() as tmp:
                so = Path(tmp)/"palette.so"
                run(["cc","-shared","-fPIC","-Wall","-Wextra","-Werror","-x","c","-o",so,"-"],
                    input="#include <stdint.h>\n"+s.emit(plan,sig),text=True,check=True)
                call = CDLL(str(so)).test
                call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
                call.restype = c_uint16
                data = [0x1d00,0xbeef,0xc3]+[0xaaaa]*len(plan.slots)
                out = (c_uint16*len(data))(*data)
                if address == s.SCALE:
                    self.assertEqual(call(0x8421,50,0xabcd,out),0x8421)
                    self.assertEqual(out[:3],[50,0xabcd,1])
                    self.assertEqual(call(0x8421,51,0xabcd,out),0x7fff)
                    self.assertEqual(out[:3],[0,255,0])
                    self.assertEqual(call(0x7fff,49,0xabcd,out),29*0x421)
                    self.assertEqual(out[:3],[31*245%256,255,0])
                    continue
                src = 3+plan.slots.index(0x3000)
                dst = 3+plan.slots.index(0x10000)
                if address == s.COPY:
                    self.assertEqual(call(50,0,0,out),65535)
                    self.assertEqual(list(out),data)
                    ptr = 3+plan.slots.index(rules.PROBE_D+14)
                    out[ptr:ptr+2] = [0x3000,0x7e]
                    out[src:src+256] = range(256)
                    self.assertEqual(call(50,0,0,out),255)
                    self.assertEqual(out[dst-1:dst+257],[0xaaaa,*range(256),0xaaaa])
                else:
                    for a,y in ((0,0x3000),(9,0x3000),(1,0x3001)):
                        self.assertEqual(call(a,1,y,out),65535)
                        self.assertEqual(list(out),data)
                    out[src:src+256] = [31]*256
                    out[dst:dst+256] = [0]*256
                    self.assertEqual(call(3,1,0x3000,out),256)
                    self.assertEqual(out[dst:dst+256],[0]*16+[31]*240)
                    self.assertEqual(out[dst+256:dst+512],[-(7936//3)&65535]*16+[0]*240)
                    self.assertEqual(out[dst+1024:dst+1280],[7936]*256)
                    self.assertEqual(out[dst+1792:dst+2305],[0]*512+[0xaaaa])

    def test_action_empty_pool_skips_both_writes_but_consumes_bank_byte(self):
        s = action_contracts
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        for kind, advance in (("action_insert",2), ("action_long",3)):
            plan = s.ActionPlan(kind,s.NODES,False,True,0,())
            with TemporaryDirectory() as tmp:
                so = Path(tmp)/"action.so"
                run(["cc","-shared","-fPIC","-Wall","-Wextra","-Werror","-x","c","-o",so,"-"],
                    input="#include <stdint.h>\n"+s.emit(plan,sig),text=True,check=True)
                call = CDLL(str(so)).test
                call.restype = c_uint16
                call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
                _,_,words = plan.sample(70*16,0,0,[0x5555]*len(s.NODES))
                data = [0x1d00,0xbeef,0xc3,*words]
                out = (c_uint16*len(data))(*data)
                self.assertEqual(call(123,456,5,out),123)
                data[:3] = [456,5+advance,0x41]
                data[6] = 5
                self.assertEqual(list(out),data)

    def test_command_ring_wrap_and_conditional_write(self):
        address = 0xc0abe0
        calls = SimpleNamespace(contracts={address: {("JSL", False, False)}})
        with patch.object(queue_contracts, "path", return_value=(
                [(0xc0ac05, "STA", "absl", 0x2143)], address+44)):
            rule = rules.port_rule(calls, address, 44)
            with self.assertRaises(UnsupportedLeaf):
                rules.port_rule(calls, address, 43)
        self.assertEqual(rule.effects, ((0xc0ac05, 0x2143),))
        with TemporaryDirectory() as tmp:
            library = Path(tmp)/"ring.so"
            run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-x", "c", "-o", library, "-"],
                input="#include <stdint.h>\n"+rule.body, text=True, check=True)
            call = CDLL(str(library)).rule_c0abe0
            call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
            call.restype = c_uint16
            data = [0x1d00,0xbeef,0xc3,0x5507,1,2,3,4,0x6780,0xbeef]
            out = (c_uint16*10)(*data)
            self.assertEqual(call(0xab12,0x4567,0x89ab,out), 0xab00)
            self.assertEqual(list(out), [7,0xab,0x43,0x5500,1,2,3,0x9204,0x6700,0xbeef])
            out[3] = 8
            before = list(out)
            self.assertEqual(call(1,0,0,out), 65535)
            self.assertEqual(list(out), before)
            self.assertEqual(call(0xab00,0x4567,0x89ab,out), 0xab57)
            self.assertEqual(list(out), [0x67,0xab,0x41,*before[3:9],87])

    def test_record_digest_includes_private_helpers(self):
        r = record_open
        for address, size in ((r.OPEN, 671), (r.CLEAR, 99)):
            spans = r.SPANS + (r.EXTRA if address == r.OPEN else ())
            image = bytearray(0x50000)
            calls = SimpleNamespace(image=image, insns={}, contracts={address: {("JSR", False, False)}})
            digest = sha256(bytes(size + sum(n for _, n in spans))).hexdigest()
            with patch.dict(r.DIGESTS, {address: (digest, "")}):
                with self.assertRaisesRegex(UnsupportedLeaf, "record decode"):
                    r.recognize(calls, address, size, [])
                for helper, length in spans:
                    last = helper - 0xc00000 + length - 1
                    image[last] = 1
                    with self.assertRaisesRegex(UnsupportedLeaf, "unproven record dependency"):
                        r.recognize(calls, address, size, [])
                    image[last] = 0

    def test_record_rejections_and_successful_sentinel_returns(self):
        r = record_open
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        for packed in (False, True):
            for kind in ("open_record", "clear_record"):
                plan = r.RecordPlan(kind, r.SLOTS, packed, True, 0, ())
                with self.subTest(kind=kind, packed=packed), TemporaryDirectory() as tmp:
                    so = Path(tmp)/"record.so"
                    run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                         "-x", "c", "-o", so, "-"], input="#include <stdint.h>\n"+r.emit(plan, sig),
                        text=True, check=True)
                    call = CDLL(str(so)).test
                    call.restype = c_uint16
                    call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
                    table_words = sum(span*count//2 for _, _, _, span, count in plan.columns)

                    def invoke(a, words):
                        data = [0x1d00, 0xbeef, 0xc3, *words, *([0]*table_words)]
                        out = (c_uint16*len(data))(*data)
                        self.assertEqual(call(a, 17, 23, out), 65535)
                        return data, list(out)

                    for a, _, words in plan.invalid():
                        before, after = invoke(a, words)
                        self.assertEqual(after, before)
                    opening = kind == "open_record"
                    a, _, words = plan.sample(16*11*(4 if opening else 2), 0, 0, [0]*len(r.SLOTS))
                    before, after = invoke(a, words)
                    if opening:
                        self.assertEqual(after[:3], [7*82, 82, 1])
                        self.assertEqual(after[3+r.SLOTS.index(0x1d00-24)], 8)
                        self.assertEqual(after[3+r.SLOTS.index(0x1d00-8)], 65535)
                        start = 3+r.SLOTS.index(0xb0)
                        self.assertEqual(after[start:], before[start:])
                    else:
                        self.assertEqual(after[:3], [17, 23, 1])
                        self.assertEqual(after[3:], before[3:])

    def test_stream_overlap_and_late_failures_preserve_whole_frame(self):
        s = stream_contracts
        plan = s.StreamPlan("expand",s.SLOTS,False,False,0,())
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        with TemporaryDirectory() as tmp:
            so = Path(tmp)/"expand.so"
            run(["cc","-shared","-fPIC","-Wall","-Wextra","-Werror","-x","c","-o",so,"-"],
                input="#include <stdint.h>\n"+s.emit(sig),text=True,check=True)
            call = CDLL(str(so)).test
            call.restype = c_uint16
            call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
            for a,x,w in plan.invalid():
                data = [0x1d00,0xbeef,0xc3,*w]
                out = (c_uint16*len(data))(*data)
                self.assertEqual(call(a,x,5,out),65535)
                self.assertEqual(list(out),data)
            stream = s.header(0,2)+b"\x02\x04"+s.header(4,6)+b"\0\0"+s.header(5,2)+b"\0\0\xff"
            w = plan.bind([0x7777]*len(s.SLOTS),stream)
            out = (c_uint16*(len(w)+3))(0x1d00,0xbeef,0xc3,*w)
            self.assertEqual(call(0,0,0,out),0x40ff)
            self.assertEqual(out[:3],[0x400a,len(stream)-1,65])
            self.assertEqual(out[651:657],[0x0402]*4+[0x2040,0x7777])
        with self.assertRaises(ValueError):
            s.header(7,769)

    def test_byte_index_shift_requires_both_caller_widths_and_exact_back_edge(self):
        image,graph = program("4a 88 10 fc 6b")
        calls = CallGraph(image,graph.insns)
        start = 0xc00111
        calls.contracts[start] = {("JSL",True,True)}
        with self.assertRaisesRegex(UnsupportedLeaf,"width"):
            rules.shift_rule(calls,start)
        calls.contracts[start].add(("JSL",False,True))
        self.assertEqual(rules.shift_rule(calls,start).layout.cases,4096)
        changed = bytearray(image)
        changed[0x113] += 1
        calls.image = changed
        with self.assertRaises(UnsupportedLeaf):
            rules.shift_rule(calls,start)

    def test_disjoint_jump_does_not_own_intervening_bytes(self):
        image, graph = program("a9 01 00 4c 30 01", "20 50 01 6b", "60")
        calls = CallGraph(image,graph.insns)
        leaf, code = calls.fragments(0xc00110,10,[0xc00150])
        self.assertEqual(leaf.exits,(0xc00133,))
        self.assertEqual([r[0] for r in code],[0xc00110,0xc00113,0xc00130,0xc00133])
        self.assertEqual(calls.edges[leaf.start],{0xc00130:0xc00150})
        for size, edges in ((9,[0xc00150]), (36,[0xc00150]), (10,[])):
            with self.assertRaisesRegex(UnsupportedLeaf,"inventory"):
                calls.fragments(0xc00110,size,edges)
        bad = bytearray(image)
        bad[0x114] += 1
        with self.assertRaises(UnsupportedLeaf):
            CallGraph(bad,graph.insns).fragments(0xc00110,10,[0xc00150])

    def test_multiple_exits_have_no_fallthrough_and_all_get_controls(self):
        image, graph = program("d0 02 1a 6b 3a 6b")
        calls = CallGraph(image,graph.insns)
        leaf, code = calls.fragments(0xc00110,6,[])
        self.assertEqual(leaf.exits,(0xc00113,0xc00115))
        with patch.object(windows,"domain",return_value=("test",[(0x3000,2)],(),16,False)):
            _, _, body = windows.compile_window(calls,leaf,fragments=code)
        rule = rules.WindowRule(leaf.start,leaf.ret,False,tuple(code),body=body)
        self.assertEqual(rule.negative(json.dumps(rule.local_answer())).count("return a^65535u;"),2)
        with self.assertRaisesRegex(UnsupportedLeaf,"unreachable"):
            windows.flow_shapes(code,{})

    def test_nmi_plan_checks_both_allocator_pages_and_tick_carry(self):
        plan = poll_contracts.VBlankPlan("blank",tuple(range(90)),False,False,512,())
        cases = set()
        for n in range(0,512,16):
            _, _, w = plan.sample(n,0,0,[0]*90)
            cases.add(((w[81]>>8 | (w[82]&255)<<8)==0x2000,
                       (w[83]>>8 | (w[84]&255)<<8)==65535))
            self.assertEqual(w[0]&255,w[0]>>8)
            self.assertEqual(w[88]&255,w[88]>>8)
        self.assertEqual(len(cases),4)
        self.assertEqual(len(list(plan.invalid())),6)

    def test_sprite_buffers_cover_last_object_and_extra_packed_byte(self):
        s = sprite_contracts
        self.assertEqual(len(set(s.SLOTS)),len(s.SLOTS))
        plan = s.SpritePlan("sprite_emit",s.SLOTS,False,False,1024,())
        text = s.emit(s.EMIT,"uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)")
        with TemporaryDirectory() as tmp:
            so = Path(tmp)/"emit.so"
            run(["cc","-shared","-fPIC","-Wall","-Wextra","-Werror","-x","c","-o",so,"-"],
                input="#include <stdint.h>\n"+text,text=True,check=True)
            call = CDLL(str(so)).test
            call.restype = c_uint16
            call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
            for mode in (1,2):
                _,_,w = plan.sample(16*(9+mode),0,0,[0]*len(s.SLOTS))
                data = [0x1d00,0xbeef,0xc3,*w]
                j = s.SLOTS.index(0x3000)+3
                data[j:j+3] = [0x3401,0x0012,1]
                out = (c_uint16*len(data))(*data)
                call(0x3000,0,5,out)
                self.assertEqual(out[1],0x3000)  # capacity exit before advancing Y
                base = 0x500 if mode==1 else 0x800
                self.assertEqual(out[s.SLOTS.index(base+510)+3],0x1234)
                self.assertEqual(out[s.SLOTS.index(base+542)+3],0x8000)
                self.assertEqual(out[s.SLOTS.index(base+544)+3],0)
            for a,x,w in plan.invalid():
                data = [0x1d00,0xbeef,0xc3,*w]
                out = (c_uint16*len(data))(*data)
                self.assertEqual(call(a,x,5,out),65535)
                self.assertEqual(list(out),data)

    def test_font_windows_reject_bank_wrap_and_short_reference(self):
        plan = windows.Plan("measure",(),False,False,16,())
        image = bytearray(0x40000)
        for k in range(4):
            ptr = 0x3f054+k*12
            image[ptr:ptr+3] = (0xc01000+k*256).to_bytes(3,"little")
        self.assertEqual(len(plan.constants(image)),8+4*65)
        for bad in (0xc0ff80,0xc40000,0x7e0000):
            image[ptr:ptr+3] = bad.to_bytes(3,"little")
            with self.assertRaisesRegex(UnsupportedLeaf,"font"):
                plan.constants(image)

    def test_save_copy_covers_every_physical_pair_and_alias(self):
        plan = windows.Plan("save_copy", (), False, False, 576, ((0,5),))
        seen = {(a,x) for n in range(plan.cases) for a,x,_ in [plan.sample(n,0,0,[])]}
        self.assertEqual(seen, {(a,x) for a in range(6) for x in range(6)})
        self.assertEqual([(a,x) for a,x,_ in plan.invalid()], [(6,4),(0,6)])

    def test_save_load_geometry_rejects_cross_title_stride_or_size(self):
        for record in (1280,1360):
            size = record-32-473-698
            ops = [("LDY","immx",record*2)]
            for count in (473,698,size):
                ops.extend([("LDA","immm",count),("JSL","absl",0x123456)])
            self.assertTrue(windows.frame_load(ops))
            ops[0] = ("LDY","immx",(2640-record)*2)
            self.assertFalse(windows.frame_load(ops))
            ops[-2] = ("LDA","immm",size+1)
            self.assertFalse(windows.frame_load(ops))

    def test_mixed_width_index_gate_requires_both_exits_to_set_m(self):
        # CPX and BCC use X and C, never the incoming M. An ordinary
        # instruction on either successor would invalidate the join.
        gate = bytearray.fromhex("e0 40 00 90 03 c2 20 6b e2 20 6b")
        self.assertTrue(index_width_gate(gate, 0xc00000))
        for pos in (0, 3, 5, 6, 8, 9):
            bad = gate.copy()
            bad[pos] = 0xea
            self.assertFalse(index_width_gate(bad, 0xc00000))
        self.assertFalse(index_width_gate(gate[:9], 0xc00000))

    def test_bank_push_can_only_feed_an_eight_bit_accumulator_pull(self):
        code = [(1, "PHB", "imp", 0), (2, "SEP", "imm8", 32),
                (3, "PLA", "imp", 0), (4, "RTL", "imp", 0)]
        self.assertEqual(windows.flow_shapes(code, {})[4], (True, ()))
        for op in ("PLX", "PLY"):
            with self.assertRaisesRegex(UnsupportedLeaf, "pull"):
                windows.flow_shapes(code[:2]+[(3, op, "imp", 0)]+code[3:], {})
        with self.assertRaisesRegex(UnsupportedLeaf, "pull"):
            windows.flow_shapes(code[:1]+code[2:], {})

    def test_nested_gather_scatter_aborts_without_partial_writes(self):
        lines = []
        windows.emit_nested(lines.append, 0xc00020, (10, 12, 18), (10, 12, 14, 18),
                            2, 0x1ce0, "return 65535u;")
        text = """
        #include <stdint.h>
        static uint16_t leaf_c00020(uint16_t a, uint16_t x, uint16_t y, uint16_t *h) {
            h[3] += h[6]; h[4] += h[7]; h[5] += h[0];
            h[0]=x; h[1]=y; h[2]=a ? 256 : 0;
            return 65535;
        }
        uint16_t test(uint16_t a, uint16_t *out) {
            uint16_t *w=out+3, x=1,y=2,c=0,z=0,v=0,n=0;
        """ + "\n".join(lines) + """
            return x+y+c+z+v+n+(a==65535);
        }
        """
        with TemporaryDirectory() as tmp:
            so = Path(tmp)/"nested.so"
            run(["cc","-shared","-fPIC","-Werror","-Wall","-Wextra","-x","c","-o",so,"-"],
                input=text, text=True, check=True)
            call = CDLL(str(so)).test
            call.restype = c_uint16
            call.argtypes = [c_uint16,POINTER(c_uint16)]
            initial = [0,0,0,10,20,30,40,50,60]
            out = (c_uint16*len(initial))(*initial)
            self.assertEqual(call(1,out), 65535)
            self.assertEqual(list(out), initial)
            self.assertEqual(call(0,out), 4)
            self.assertEqual(list(out), [0,0,0,60,80,30,40+0x1ce0,50,60])

    def test_queue_wrap_and_rejections_leave_all_fields_intact(self):
        plan = queue_contracts.QueuePlan("queue_x", (), False, False, 0, ())
        sig = "uint16_t test(uint16_t first,uint16_t second,uint16_t third,uint16_t *out)"
        with TemporaryDirectory() as tmp:
            so = Path(tmp)/"queue.so"
            run(["cc","-shared","-fPIC","-Wall","-Wextra","-Werror","-x","c","-o",so,"-"],
                input="#include <stdint.h>\n"+queue_contracts.emit(plan, sig), text=True, check=True)
            call = CDLL(str(so)).test
            call.restype = c_uint16
            call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
            data = [0x1d00,0xbeef,65,0x08f8,0,0,0,0,0,1,0xab00]+[0]*128+[0x1234,0x8001]
            for j, value in ((3,0xf8), (3,0x08f9), (4,128), (9,0x1200)):
                out = (c_uint16*len(data))(*data)
                out[j] = value
                before = list(out)
                self.assertEqual(call(0x77,0x201,0x1234,out),65535)
                self.assertEqual(list(out),before)
            out = (c_uint16*len(data))(*data)
            self.assertEqual(call(0x77,0x201,0x1234,out),256)
            self.assertEqual(list(out[:5]), [1,0,193,0x0800,0])
            self.assertEqual(list(out[5:9]), [0x177,0x3402,0x112,0x1234])
            self.assertEqual(list(out[9:11]), [0x202,0xab08])
            self.assertEqual(out[-6:-2], out[5:9])

    def test_poll_rebases_only_declared_fields_and_not_the_status_register(self):
        self.assertEqual(poll_contracts.rebase(0x1d65),101)
        self.assertEqual(poll_contracts.rebase(0x7ffe),0x7ffe)
        for addr in (0x1d64,0x1d8c,0x4212,0x8004):
            with self.assertRaises(UnsupportedLeaf):
                poll_contracts.rebase(addr)

    def test_window_flow_validates_loop_stack_and_width_joins(self):
        loop = [(1, "BRA", "rel8", 0), (2, "PHA", "imp", 0),
                (3, "PLX", "imp", 0), (4, "BNE", "rel8", 0), (5, "RTL", "imp", 0)]
        self.assertEqual(windows.flow_shapes(loop, {1: 4, 4: 2})[3], (False, (2,)))
        for op in ((3, "NOP", "imp", 0), (3, "SEP", "imm8", 32)):
            with self.assertRaises(UnsupportedLeaf):
                windows.flow_shapes(loop[:2]+[op]+loop[3:], {1: 4, 4: 2})
        join = [(1, "BEQ", "rel8", 0), (2, "SEP", "imm8", 32), (3, "RTL", "imp", 0)]
        with self.assertRaisesRegex(UnsupportedLeaf, "width"):
            windows.flow_shapes(join, {1: 3})
        with self.assertRaisesRegex(UnsupportedLeaf, "escaping"):
            windows.flow_shapes(join, {1: 100})
        normalized = join[:2]+[(3, "REP", "imm8", 32), (4, "RTL", "imp", 0)]
        self.assertEqual(windows.flow_shapes(normalized, {1: 3})[4], (False, ()))

    def test_window_column_binding_uses_correct_patch_and_stride(self):
        plan = windows.Plan("stats", (), False, False, 0, ())
        with self.assertRaisesRegex(UnsupportedLeaf, "missing read-only"):
            plan.constants(bytes(1024))
        image = bytearray(0x155000+64*39)
        image[0x155000+31:0x155000+35] = bytes([1, 2, 3, 4])
        image[0x155000+70] = 5
        self.assertEqual(plan.constants(image)[:3], (513, 1027, 5))
        self.assertEqual(len(plan.constants(image)), 128)
        image[0x155000+70] = 8
        self.assertEqual(plan.constants(image)[2], 8)

    def test_window_controller_cases_and_rejections(self):
        slots = (*range(0x1d65, 0x1d8d, 2), 0x4212, 0x436c)
        plan = windows.Plan("repeat", slots, False, False, 1024, ())
        cases = set()
        for n in range(0, plan.cases, 16):
            _, _, values = plan.sample(n, 0, 0, [0]*len(slots))
            w = dict(zip(slots, values))
            self.assertEqual(w[0x4212] & 1, 0)
            self.assertEqual(w[0x1d7b] & 0x4000, 0x4000)
            self.assertNotEqual(w[0x1d81], 1)
            self.assertEqual(w[0x1d87], 0x7e)
            cases.add((w[0x1d85], w[0x436c], bool(w[0x1d7b]&0x8000)))
        self.assertEqual(len(cases), 8)
        self.assertEqual(len(list(plan.invalid())), 5)

    def test_window_normalizes_accumulator_at_checked_call_boundary(self):
        code = [(1, "SEP", "imm8", 32), (2, "JSR", "abs", 100),
                (3, "REP", "imm8", 48), (4, "RTS", "imp", 0)]
        shapes = windows.flow_shapes(code, {})
        self.assertTrue(shapes[2][0])
        self.assertFalse(shapes[3][0])
        self.assertFalse(shapes[4][0])

    def test_window_rejects_late_index_without_publishing_earlier_writes(self):
        # JSR increment, save A, load unaligned word at index X and store it at Y.
        body = "20 30 01 8d 00 32 bd 00 30 99 00 30 6b"
        image, graph = program(body, "1a 60")
        calls = CallGraph(image, graph.insns)
        with patch.object(windows, "domain", return_value=("test", [(0x3000, 4)], (), 16, False)):
            rule = rules.window_rule(calls, 0xc00110, 13, [0xc00130])
        self.assertEqual(rule.layout.slots, (0x3000, 0x3002, 0x3200))
        answer = json.dumps(rule.local_answer())
        for broken in (False, True):
            code = rule.negative(answer) if broken else rule.render(answer)
            with TemporaryDirectory() as tmp:
                so = Path(tmp)/"test.so"
                run(["cc", "-shared", "-fPIC", "-Werror", "-Wall", "-Wextra", "-x", "c",
                     "-o", so, "-"], input="#include <stdint.h>\n"+code, text=True, check=True)
                call = CDLL(str(so)).rule_c00110
                call.restype = c_uint16
                call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
                initial = [0x1d00, 0xbeef, 1, 0x2211, 0x4433, 0]
                for x, y in ((1, 3), (3, 0), (65535, 0)):
                    out = (c_uint16*6)(*initial)
                    self.assertEqual(call(5, x, y, out), 65535)
                    self.assertEqual(list(out), initial)
                out = (c_uint16*6)(*initial)
                self.assertEqual(call(5, 1, 2, out), 0xccdd if broken else 0x3322)
                self.assertEqual(list(out), [1, 2, 1, 0x2211, 0x3322, 6])

    def test_stride_search_proves_bounds_and_edges(self):
        # A synthetic four-element search, independent of source routine PCs.
        body = ("c2 31 0b 7b 69 f0 ff 5b a9 00 00 85 0e 80 16 "
                "a0 0c 00 22 50 01 c0 aa bd 00 40 d0 04 a5 0e 80 0d "
                "a5 0e 1a 85 0e c9 04 00 d0 e5 a9 ff ff 2b 6b")
        image, graph = program(body, "", "6b")
        calls = CallGraph(image, graph.insns)
        leaf = calls.scan(0xc00110)
        code = rules.scalar_code(image, leaf)
        with self.assertRaises(UnsupportedLeaf):
            strides.recognize(calls, leaf, code)  # not a multiply helper
        with patch.object(strides, "product") as check:
            layout = strides.recognize(calls, leaf, code)
            check.assert_called_once_with(calls, 0xc00150)
            self.assertEqual(layout.slots, (0x4000, 0x400c, 0x4018, 0x4024, 0x1cfe))
            for i in range(5):
                _, _, words = layout.sample(i*16, 0, 0, (0,)*5)
                self.assertEqual(words.index(0), i)
            for index, value in ((2, 21), (7, 3), (9, 12), (13, 97), (14, -26)):
                bad = list(code)
                bad[index] = (*code[index][:3], value)
                self.assertIsNone(strides.recognize(calls, leaf, bad))
            for index, value in ((3, 1), (6, 0xffe0), (6, 0x1d00)):
                bad = list(code)
                bad[index] = (*code[index][:3], value)
                with self.assertRaisesRegex(UnsupportedLeaf, "stride slots"):
                    strides.recognize(calls, leaf, bad)

    def test_stride_byte_add_preserves_hidden_byte_and_adjacent_memory(self):
        layout = strides.Stride("add", 95, 6, 0x4000, tuple(range(18)))
        code = layout.emit("uint16_t probe(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)")
        with TemporaryDirectory() as tmp:
            so = Path(tmp)/"test.so"
            run(["cc", "-shared", "-fPIC", "-Werror", "-Wall", "-Wextra", "-x", "c",
                 "-o", so, "-"], input="#include <stdint.h>\n"+code, text=True, check=True)
            call = CDLL(str(so)).probe
            call.restype = c_uint16
            call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
            for a, x, words in layout.invalid():
                initial = [0x1d00, 0xbeef, 0xc3, *words]
                out = (c_uint16*21)(*initial)
                self.assertEqual(call(a, x, 0, out), 65535)
                self.assertEqual(list(out), initial)
            for left, right, low, flags in ((127, 1, 128, 0xc0), (255, 1, 0, 3),
                                             (128, 128, 0, 0x43), (12, 43, 55, 0)):
                initial = [0xaaaa]*18+[left, right, 0x55ff]
                out = (c_uint16*21)(*initial)
                self.assertEqual(call(6, 0, 0, out), 0x100 | low)
                self.assertEqual(list(out), [475, 95, flags, *initial[3:-1], 0x5500 | low])

    def test_stride_chain_covers_every_head_length_and_status(self):
        layout = strides.Stride("count", 45, 8, 0x4000, tuple(range(9)))
        seen = set()
        for n in range(layout.cases):
            head, _, words = layout.sample(n, 0, 0, (0,)*9)
            nodes = set()
            node = head
            while node != 65535:
                self.assertNotIn(node, nodes)
                nodes.add(node)
                node = words[node]
            seen.add((head, len(nodes), n % 16))
        self.assertEqual(len(seen), 16*(8*8+1))

    def test_record_lookup_rejects_changed_branches_and_aliases(self):
        from types import SimpleNamespace
        leaf = SimpleNamespace(frameless=True, bare=False, ret="RTS")
        ops = [("LDA","abs",0x8958), ("CMP","immm",65535), ("BNE","rel8",5),
               ("LDA","immm",0), ("BRA","rel8",19), ("LDA","abs",0x8958),
               ("ASL","imp",0), ("TAX","imp",0), ("LDA","absx",0x88e4),
               ("LDY","immx",82), ("JSL","absl",0xc00100), ("TAX","imp",0),
               ("LDA","absx",0x865e), ("RTS","imp",0)]
        code = [(i,*op) for i,op in enumerate(ops)]
        with patch.object(records, "product"):
            layout = records.recognize(None, leaf, code)
            self.assertTrue(layout.guarded)
            self.assertEqual(layout.slots[layout.records+7], 0x865e+7*82)
            for i in (1,2,3,4,5,8,9):
                bad = list(code)
                bad[i] = (*code[i][:3], code[i][3]+1)
                self.assertIsNone(records.recognize(None, leaf, bad))
            for base in (0x88e3, 0x88e4, 0x8959):
                bad = list(code)
                bad[12] = (*code[12][:3], base)
                with self.assertRaisesRegex(UnsupportedLeaf, "alias"):
                    records.recognize(None, leaf, bad)

    def test_chain_guards_preserve_frame_even_on_late_failure(self):
        for packed in (False, True):
            count = (4 if packed else 8)+40+16+1
            layout = records.Layout(packed, "chain", False, 0x89d4, tuple(range(count)))
            code = layout.emit("uint16_t probe(uint16_t first, uint16_t second, uint16_t third, uint16_t *out)")
            with TemporaryDirectory() as tmp:
                so = Path(tmp)/"test.so"
                run(["cc", "-shared", "-fPIC", "-Werror", "-Wall", "-Wextra", "-x", "c",
                     "-o", so, "-"], input="#include <stdint.h>\n"+code, text=True, check=True)
                call = CDLL(str(so)).probe
                call.restype = c_uint16
                call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
                for a, words in layout.invalid():
                    initial = [0x1d00, 0xbeef, 0xc3, *words]
                    out = (c_uint16*len(initial))(*initial)
                    self.assertEqual(call(a, 2, 3, out), 65535)
                    self.assertEqual(list(out), initial)
                # Eight nodes and an odd selector exercise the upper packed byte.
                words = [0xffff]*count
                words[3 if packed else 7] = 0x07ff if packed else 7
                words[layout.records+35] = 0
                for i in range(7):
                    words[layout.nodes+2*i+1] = i+1
                out = (c_uint16*(count+3))(0x1d00, 0xbeef, 0xc3, *words)
                self.assertEqual(call(7, 2, 3, out), 1)
                self.assertEqual(out[:3], [0x89d4+7*45, 0x8650+7*82, 1])
                self.assertEqual(out[3+layout.nodes:3+layout.nodes+16:2], [0]*8)

    def test_composed_calls_share_slots_and_preserve_status(self):
        # LDA D+27; JSR increment-and-store; JSL add shared word; STA D+29.
        body = "a5 1b 20 30 01 22 50 01 c0 85 1d 6b"
        image, graph = program(body, "1a 8d 00 30 60", "6d 00 30 6b")
        edges = [0xc00130, 0xc00150]
        rule = rules.compose(CallGraph(image, graph.insns), 0xc00110, 12, edges)
        self.assertEqual(rule.words, ((0x1d1b, False), (0x1d1d, False), (0x3000, False)))
        self.assertEqual(rule.sites, ((0xc00112, edges[0]), (0xc00115, edges[1])))
        answer = json.dumps(rule.local_answer())
        with self.assertRaises(ValueError):
            rule.render('{"composition":"arbitrary code"}')
        for broken in (False, True):
            code = rule.negative(answer) if broken else rule.render(answer)
            with TemporaryDirectory() as tmp:
                so = Path(tmp)/"test.so"
                run(["cc", "-shared", "-fPIC", "-Werror", "-Wall", "-Wextra", "-x", "c",
                     "-o", so, "-"], input="#include <stdint.h>\n"+code, text=True, check=True)
                call = CDLL(str(so)).rule_c00110
                call.restype = c_uint16
                call.argtypes = [c_uint16]*3+[POINTER(c_uint16)]
                out = (c_uint16*6)(0x1d00, 0xbeef, 1, 0x3fff, 0, 0xffff)
                self.assertEqual(call(0, 2, 3, out), 0x7ffe if broken else 0x8001)
                self.assertEqual(list(out), [2, 3, 0xc0, 0x3fff, 0x8001, 0x4000])

    def test_composition_rejects_unsafe_edges_and_aliases(self):
        for body, child, edges in (
                ("20 30 01 6b", "6b", [0xc00130]),  # wrong return
                ("20 30 01 6b", "20 30 01 60", [0xc00130]),  # recursion
                ("20 30 01 6b", "a5 04 60", [0xc00130]),  # external DP
                ("20 30 01 6b", "60", [0xc00150]),  # inventory disagrees
                ("20 30 01 6b", "e2 20 60", [0xc00130]),  # M8 child exit
                ("a5 18 20 30 01 85 19 6b", "60", [0xc00130]),
                ("ad 00 1d 20 30 01 6b", "60", [0xc00130])):
            with self.subTest(body=body, child=child), self.assertRaises(UnsupportedLeaf):
                image, graph = program(body, child)
                rules.compose(CallGraph(image, graph.insns), 0xc00110, len(bytes.fromhex(body)), edges)

    def test_composed_short_exit_is_not_a_generic_scalar_abi(self):
        image, graph = program("20 30 01 e2 20 6b", "60")
        calls = CallGraph(image, graph.insns)
        with self.assertRaises(UnsupportedLeaf):
            calls.resolve(0xc00110)
        self.assertTrue(rules.compose(calls, 0xc00110, 6, [0xc00130]).exit_m8)

    def test_extended_pair_requires_all_callers_to_store_both_words(self):
        child = "c2 31 0b 7b 69 f2 ff 5b a5 1c 8d 00 20 a5 1e 8d 02 20 2b 60"
        pair = "85 0e a5 06 85 10 20 30 01"
        image, graph = program(pair+" 6b", child)
        leaf, _, slots = CallGraph(image, graph.insns).resolve(0xc00130)
        self.assertEqual(leaf.dp_args, (14, 16))
        with self.assertRaisesRegex(UnsupportedLeaf, "escapes WRAM"):
            leaf.addresses(slots, 0x1fef)
        for body in ("f0 06 "+pair, pair+" 20 30 01", pair.replace("85 10", "85 12")):
            image, graph = program(body+" 6b", child)
            with self.assertRaises(UnsupportedLeaf):
                CallGraph(image, graph.insns).resolve(0xc00130)

    def test_low_wram_below_nested_frames(self):
        prefix = "c2 31 0b 48 7b 69 f0 ff 5b 68 "
        image, graph = program(prefix+"22 30 01 c0 2b 6b", prefix+"ad fe 1b 2b 6b")
        leaf, _, slots = CallGraph(image, graph.insns).resolve(0xc00110)
        self.assertEqual(leaf.addresses(slots, 0x1c20), (0x1bfe,))
        with self.assertRaisesRegex(UnsupportedLeaf, "DP arena"):
            leaf.addresses(slots, 0x1c1f)
        for address in ("ff 1b", "00 1c", "fe 1f"):
            image, graph = program(f"ad {address} 6b")
            with self.assertRaisesRegex(UnsupportedLeaf, "reserved scalar"):
                CallGraph(image, graph.insns).resolve(0xc00110)

    def test_word_immediate_after_short_accumulator_call(self):
        image, _ = program("e2 20 a9 23 22 30 01 c0 09 00 04 6b", "c2 31 6b")
        graph = trace(image, [(0xc00100, 0)], {}, infer_returns=True)
        call, summary = self.compile_host(image, graph)
        self.assertEqual(summary["routines"]["leaf_c00130"]["entry_m"], [8])
        out = (c_uint16*3)(0x1d00, 0, 0)
        self.assertEqual(call(0xaabb, 4, 5, out), 0xae23)
        self.assertEqual(list(out), [4, 5, 0x80])
        image, graph = program("e2 20 22 30 01 c0 c2 20 6b", "e2 20 6b")
        with self.assertRaises(UnsupportedLeaf):
            CallGraph(image, graph.insns).resolve(0xc00110)

    def test_constant_call_does_not_publish_generic_helper(self):
        image, graph = program("a9 0a 00 22 30 01 c0 6b",
                               "aa bd e4 88 29 ff 00 89 80 00 f0 03 09 00 ff 6b")
        units, summary = plan(image, graph, (0xc00110, 0xc00130))
        self.assertEqual(units["leaf_c00110"][2], (0x88ee,))
        self.assertEqual(set(summary["missing_required"]), {"$C00130"})
        self.assertIn("unbound read", summary["excluded"]["$C00130"])

    def test_sep_normalizes_both_accumulator_widths_and_requires_word_return(self):
        parent = "22 30 01 c0 e2 20 22 30 01 c0 c2 20 6b"
        image, graph = program(parent, "e2 20 a9 85 c2 20 6b")
        leaf, code, slots = CallGraph(image, graph.insns).resolve(0xc00130)
        self.assertEqual(leaf.entry_m, (8, 16))
        image, graph = program(parent, "e2 20 a9 85 6b")
        with self.assertRaises(UnsupportedLeaf):
            CallGraph(image, graph.insns).resolve(0xc00130)

    def test_status_restore_preserves_hidden_b_not_index_high_bytes(self):
        # PHP; SEP #$30; EOR #$FF; INC; STA $28; STX $29; STY $2A; PLP; RTL
        call, _ = self.compile_host(*program("08 e2 30 49 ff 1a 8d 28 00 8e 29 00 8c 2a 00 28 6b"))
        for value in (0x1200, 0x1280, 0x12ff):
            for p in (0, 1, 2, 0x40, 0x80, 0xc3):
                out = (c_uint16*5)(0x1d00, 0, p, 0xaaaa, 0xbbbb)
                low = -value & 255
                self.assertEqual(call(value, 0x3456, 0x789a, out), 0x1200 | low)
                self.assertEqual(list(out), [0x56, 0x9a, p, 0x5600 | low, 0xbb9a])

    def test_bare_arithmetic_uses_read_only_incoming_d(self):
        call, summary = self.compile_host(*program("65 04 6b"))
        self.assertEqual(summary["caller_dp"], {"leaf_c00110": [4]})
        for p, result, flags in ((0, 0x7fff, 0), (1, 0x8000, 0xc0)):
            out = (c_uint16*4)(0x1d00, 0, p, 1)
            self.assertEqual(call(0x7ffe, 2, 3, out), result)
            self.assertEqual(list(out), [2, 3, flags, 1])
        for body in ("65 0f 6b", "65 10 6b", "85 04 6b", "e2 30 6b"):
            image, graph = program(body)
            with self.assertRaises(UnsupportedLeaf):
                CallGraph(image, graph.insns).resolve(0xc00110)

    def test_return_only_targets_and_width_restore(self):
        for body, mask in (("6b", 0xc3), ("c2 31 6b", 0xc2), ("e2 20 c2 31 6b", 0xc2)):
            call, _ = self.compile_host(*program(body))
            out = (c_uint16*3)(0x1d00, 0, 0xc3)
            self.assertEqual(call(1, 0xff02, 0xff03, out), 1)
            self.assertEqual(list(out), [0xff02, 0xff03, mask])

    def compile_host(self, image, graph):
        routines, summary = plan(image, graph, (0xc00110,))
        self.assertEqual(summary["excluded"], {})
        folder = Path(self.enterContext(TemporaryDirectory()))
        binary = folder / "calls.so"
        source = "#include <stdint.h>\n"+"".join(code for _, code, _ in routines.values())
        run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
             "-x", "c", "-", "-o", binary], input=source, text=True, check=True)
        library = CDLL(str(binary))
        call = library.leaf_c00110
        call.argtypes = (c_uint16, c_uint16, c_uint16, POINTER(c_uint16))
        call.restype = c_uint16
        return call, summary

    def test_nested_short_and_long_calls_forward_scalar_results_and_carry(self):
        # Store A, JSR a wrapper that JSLs a bare routine, then add
        # the newly written scalar with the callee's carry.
        image, graph = program("c2 31 8d 00 20 20 30 01 6d 02 20 6b",
                               "22 50 01 c0 60", "ad 00 20 38 69 01 00 8d 02 20 6b")
        call, summary = self.compile_host(image, graph)
        self.assertEqual(summary["compiled_callers"], ["leaf_c00130", "leaf_c00110"])
        for n in (0, 1, 0x3ffd, 0x7ffe, 0xfffd, 0xfffe, 0xffff):
            out = (c_uint16*6)(0x1d00, 0, 0xc3, 0x5555, 0xaaaa, 0xcafe)
            word = (n+2) & 65535
            total = word*2 + (n >= 65534)
            self.assertEqual(call(n, 3, 4, out), total & 65535)
            self.assertEqual(list(out[:2]), [3, 4])
            self.assertEqual(out[2] & 1, total >> 16)
            self.assertEqual(list(out[3:]), [n, word, 0xcafe])

    def test_callee_change_invalidates_every_caller_not_source_identity(self):
        def compile_arg(arg):
            image, graph = program("20 30 01 6b", "22 50 01 c0 60", f"a9 {arg} 00 6b")
            return plan(image, graph, (0xc0ff00,))[1]
        before, after = compile_arg("03"), compile_arg("04")
        self.assertIn("$C0FF00", before["missing_required"])
        for name, unit in before["routines"].items():
            changed = after["routines"][name]
            self.assertNotEqual(unit["unit_sha256"], changed["unit_sha256"])
            self.assertEqual(unit["source_sha256"] == changed["source_sha256"], name != "leaf_c00150")

    def test_frontier_counts_sites_by_width_instead_of_guessing_an_abi(self):
        image, graph = program("22 30 01 c0 e2 20 22 30 01 c0 c2 20 22 50 01 c0 6b",
                               "8a 6b", "98 6b")
        _, summary = plan(image, graph, (0xc00130,))
        first = summary["blocked_calls"][0]
        self.assertEqual(first["target"], "$C00130")
        self.assertEqual(first["sites"], 2)
        self.assertEqual(first["contracts"], {"JSL M16/X16": 1, "JSL M8/X16": 1})
        self.assertEqual(summary["missing_required"], {"$C00130": first["reason"]})

    def test_normalize_only_proven_accumulator_widths(self):
        # Two JSL sites, first M16, second M8. REP #$31 observes the
        # complete B:A before any operation and clears incoming carry.
        parent = "22 30 01 c0 e2 20 22 30 01 c0 c2 20 6b"
        image, graph = program(parent, "c2 31 69 01 00 6b")
        units, summary = plan(image, graph, (0xc00130,))
        self.assertEqual(units["leaf_c00130"][0].entry_m, (8, 16))
        self.assertEqual(summary["routines"]["leaf_c00130"]["entry_m"], [8, 16])
        for root, child in ((parent, "ea c2 31 6b"), (parent, "c2 10 6b"),
                            (parent.replace("e2 20", "e2 10"), "c2 31 6b")):
            image, graph = program(root, child)
            with self.assertRaises(UnsupportedLeaf):
                CallGraph(image, graph.insns).resolve(0xc00130)

    def test_nested_return_width_repairs_caller_immediate_and_subsequent_call(self):
        # Root enters a short call M8. Its child widens A before the
        # grandchild, which consumes a word immediate and forces X8.
        image, _ = program("e2 20 20 30 01 a9 34 00 a2 08 c2 10 22 70 01 c0 6b",
                           "c2 20 22 50 01 c0 60", "a9 12 00 e2 10 6b", "8a 6b")
        graph = trace(image, [(0xc00100, 0)], {}, infer_returns=True)
        self.assertEqual(graph.issues, set())
        self.assertEqual(graph.width_changes[0x112], (0x20, 0x10))
        self.assertEqual(graph.insns[0x115].size, 3)
        self.assertEqual(graph.insns[0x118].size, 2)
        _, summary = plan(image, graph, (0xc00170,))
        self.assertEqual(summary["missing_required"], {})
        self.assertEqual(summary["return_width_changes"]["$C00112"], [0x20, 0x10])
        self.assertEqual(summary["sites_with_native_target"], 1)
        self.assertEqual(summary["direct_sites"], 4)

    def test_two_returns_and_byte_push_survive_separate_product_paths(self):
        # BCS skips the entire product and returns A unchanged. On the
        # other path replace A's low byte from Y then pull the saved byte.
        body = "b0 12 e2 20 48 98 68 c2 20 8f 02 42 00 ea ea af 16 42 00 6b 6b"
        call, report = self.compile_host(*program(body))
        self.assertEqual(report["routines"]["leaf_c00110"]["exits"], ["$C00123", "$C00124"])
        for a in (0, 1, 255, 256, 0x7fff, 0x8080, 0xffff):
            for flags in (0, 0x40, 1, 0xc3):
                out = (c_uint16*4)(0x1d00, 0, flags, 0x5aa5)
                value = a if flags & 1 else (a >> 8)*(a & 255)
                status = flags if flags & 1 else flags | (value >> 8 & 128) | (2 if not value else 0)
                self.assertEqual(call(a, 33, 0x1234, out), value)
                self.assertEqual(list(out), [33, 0x1234, status, 0x5aa5])

    def test_unaligned_view_keeps_both_exterior_bytes_and_is_not_a_slot(self):
        call, report = self.compile_host(*program("8d 00 20 8c 02 20 ee 01 20 ad 01 20 6b"))
        row = report["routines"]["leaf_c00110"]
        self.assertEqual(row["word_views"], ["$7E:2001"])
        self.assertEqual(row["words"], ["$7E:2000", "$7E:2002"])
        for value in (0, 0xff, 0x7fff, 0xffff):
            out = (c_uint16*6)(0x1d00, 0, 0x41, 0, 0, 0xa55a)
            result = (value+1) & 65535
            self.assertEqual(call((value << 8) | 0xcd, 1, 0xab00 | (value >> 8), out), result)
            self.assertEqual(list(out[3:]), [0xcd | ((result & 255) << 8), 0xab00 | (result >> 8), 0xa55a])
            self.assertEqual(out[2], 0x41 | (result >> 8 & 128) | (2 if not result else 0))

    def test_packed_frame_reads_caller_bytes_after_scalar_slots(self):
        # Three-byte private frame: byte at +0, word at +1. Incoming
        # D+$0e/$0f are now +$11/$12. Store low to a scalar, add the
        # high byte to a private word without observing a masked byte.
        body = ("c2 31 0b 48 7b 69 fd ff 5b 68 85 01 e2 20 a5 11 8d 00 20 "
                "a5 12 85 00 c2 20 a5 00 29 ff 00 18 65 01 2b 6b")
        call, report = self.compile_host(*program(body))
        row = report["routines"]["leaf_c00110"]
        self.assertEqual(row["caller_words"], ["D+$0E"])
        self.assertEqual(row["words"], ["$7E:2000"])
        self.assertEqual(row["max_dp_bytes"], 3)
        for direct in (0x100, 0x1102, 0x1fef):
            for packed in (0, 0xff, 0x0102, 0x8000, 0xff00, 0xffff):
                out = (c_uint16*6)(direct, 0, 0xc3, 0xab00, packed, 0xa55a)
                total = 0xff80 + (packed >> 8)
                self.assertEqual(call(0xff80, 2, 3, out), total & 65535)
                self.assertEqual(list(out), [2, 3, total >> 16, 0xab00 | (packed & 255), packed, 0xa55a])

    def test_child_dp_reads_require_an_initialized_word_in_the_parent(self):
        prefix = "c2 31 0b 48 7b 69 f0 ff 5b 68 "
        child = prefix + "a5 1e 2b 6b"
        suffix = "22 30 01 c0 2b 6b"
        call, report = self.compile_host(*program(prefix+"86 0e "+suffix, child))
        self.assertEqual(report["routines"]["leaf_c00110"]["caller_words"], [])
        self.assertEqual(report["routines"]["leaf_c00130"]["caller_words"], ["D+$0E"])
        out = (c_uint16*4)(0x1300, 0, 0xc3, 0xfedc)
        self.assertEqual(call(0, 0x9876, 0x2345, out), 0x9876)
        self.assertEqual(list(out), [0x9876, 0x2345, 1, 0xfedc])
        for body in (suffix, "d0 02 86 0e "+suffix, "85 1e 2b 6b", "a5 1f 2b 6b",
                     "a5 20 2b 6b", "85 01 86 02 2b 6b", "e2 20 85 00 c2 20 a5 00 2b 6b"):
            image, graph = program(prefix+body, child)
            with self.subTest(body=body), self.assertRaises(UnsupportedLeaf):
                CallGraph(image, graph.insns).resolve(0xc00110)

    def test_recursion_wrong_return_partial_width_and_cross_call_overlap(self):
        for bodies in (("22 10 01 c0 6b",), ("20 30 01 6b", "6b"),
                       ("22 30 01 c0 6b", "e2 20 6b"),
                       ("ad 00 20 22 30 01 c0 6b", "8d 01 20 6b"),
                       ("d0 01 48 68 6b",), ("d0 02 e2 20 ad 00 20 c2 20 6b",)):
            image, graph = program(*bodies)
            calls = CallGraph(image, graph.insns)
            with self.subTest(bodies=bodies), self.assertRaises(UnsupportedLeaf):
                calls.resolve(0xc00110)
            self.assertNotIn(0xc00110, calls.compiled)

    def test_only_proven_counted_loops_and_ready_products(self):
        call, _ = self.compile_host(*program("a0 03 00 1a 88 d0 fc 6b"))
        out = (c_uint16*3)(0x1d00, 0, 0x41)
        self.assertEqual(call(0xfffe, 4, 5, out), 1)
        self.assertEqual(list(out), [4, 0, 0x43])
        for body in ("a0 00 00 1a 88 d0 fc 6b", "a0 03 00 c8 88 d0 fc 6b",
                     "a0 03 00 d0 01 88 d0 fb 6b", "8f 02 42 00 af 16 42 00 6b",
                     "8f 02 42 00 ea af 16 42 00 6b",
                     "f0 05 8f 02 42 00 ea ea af 16 42 00 6b",
                     "e2 20 8f 03 42 00 c2 20 ea af 16 42 00 6b",
                     "f0 01 60 6b", "e2 20 48 c2 20 68 6b"):
            image, graph = program(body)
            with self.subTest(body=body), self.assertRaises(UnsupportedLeaf):
                CallGraph(image, graph.insns).resolve(0xc00110)

    def test_assembly_must_reconstruct_every_byte(self):
        with TemporaryDirectory() as tmp:
            original = Path(tmp) / "original.sfc"
            original.write_bytes(b"\x12\x34")
            source = original.with_suffix(".asm")
            with self.assertRaisesRegex(ValueError, "reference"):
                assemble(source, None, None)

            def assemble_partial(args, **kwargs):
                self.assertEqual(args[-1].read_bytes(), b"")
                args[-1].write_bytes(b"\x12")

            with patch("tools.port.snes_to_gba.run", assemble_partial):
                with self.assertRaisesRegex(ProbeError, r"\$C00001"):
                    assemble(source, original, None)

    def test_mirrors_do_not_map_work_ram_or_missing_banks(self):
        for address in (0x008141, 0xc08141, 0x808141):
            self.assertEqual(offset(address, 0x300000), 0x8141)
        for address in (0x002100, 0x7effff, 0x7f0000, 0xf00000):
            self.assertIsNone(offset(address, 0x300000))
