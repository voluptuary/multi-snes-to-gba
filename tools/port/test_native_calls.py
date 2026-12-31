"""Synthetic HiROM call graphs. No game inputs, emulators or ARM tools."""
from ctypes import CDLL, POINTER, c_uint16
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.disasm.hirom import offset, trace
from tools.port.native_calls import CallGraph
from tools.port.native_leaf import UnsupportedLeaf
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
