"""Synthetic inputs only: automatic selection and isolated probe ABI."""
from ctypes import CDLL, POINTER, c_uint16
from dataclasses import replace
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.port.native_leaf import CallBinding, UnsupportedLeaf, decode, lower
from tools.port.recompile import (audit_binding, bind_probe, input_pairs, isolated_frames,
                                  probe_cases, probe_leaf)
from tools.port.routine_probe import ProbeError


def fixture(body, frame="48 7b 69 f0 ff 5b 68"):
    image = bytes.fromhex("c2 31 0b "+frame+" "+body+" 2b 60")
    return image, probe_leaf(0xc00000, 0xc00000+len(image), "RTS")


class ProbeTests(TestCase):
    def test_frameless_compare_zero_carry_and_return_flags(self):
        with TemporaryDirectory() as tmp:
            library = Path(tmp) / "flags.so"
            code = "#include <stdint.h>\n"
            for i, op in enumerate((0xc9, 0xe0, 0xc0)):
                image = bytes((0xc2, 0x31, op, 0, 0, 0x6b))
                start = 0xc00000+i
                leaf = probe_leaf(start, start+len(image), "RTL", frameless=True)
                code += lower(bytes(i)+image, leaf)
            run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                 "-x", "c", "-", "-o", library], input=code, text=True, check=True)
            lib = CDLL(str(library))
            for i in range(3):
                probe = getattr(lib, f"leaf_c0000{i}")
                probe.argtypes = (c_uint16, c_uint16, c_uint16, POINTER(c_uint16))
                probe.restype = c_uint16
                for flags in (0, 0xc3):
                    for word in (0, 1, 0x7fff, 0x8000, 0xffff):
                        args = [4, 5, 6]
                        args[i] = word
                        out = (c_uint16*3)(0x1d00, 0, flags)
                        self.assertEqual(probe(*args, out), args[0])
                        p = 1 | (flags & 64) | (2 if not word else 0) | ((word >> 8) & 128)
                        self.assertEqual(list(out), [args[1], args[2], p])

    def test_bound_calls_require_defined_arguments_and_kill_registers(self):
        def translate(body):
            image, leaf = fixture(body)
            call = CallBinding(("a", "local_2"), "effect({}, {});")
            return lower(image, replace(leaf, probe=False, calls={0xc01234: call}))

        translate("85 02 22 34 12 c0 a5 02")
        for body, reason in (("22 34 12 c0 a9 00 00", "unbound local_2"),
                             ("85 02 22 34 12 c0", "unbound a"),
                             ("85 02 22 34 12 c0 8a", "unbound x"),
                             ("85 02 18 22 34 12 c0 a5 02 69 00 00", "unbound carry"),
                             ("85 02 22 34 12 c0 f0 00 a5 02", "unbound zero"),
                             ("85 02 22 34 12 c1 a5 02", "unsupported instruction")):
            with self.subTest(body=body), self.assertRaisesRegex(UnsupportedLeaf, reason):
                translate(body)

    def test_strict_binding_must_consume_every_bit(self):
        image, leaf = fixture("a9 34 12")
        self.assertEqual(audit_binding(image, (leaf,), lambda data, _: bytes(data)),
                         dict(rejected=0, changed=8*len(image)))
        with self.assertRaisesRegex(ProbeError, "C00000 bit 0"):
            audit_binding(image, (leaf,), lambda data, _: data[1:])

    def test_scalar_read_write_alias_and_input_generation(self):
        image, leaf = fixture("ad 03 21 c9 11 00 8d 03 21 9c 10 21")
        bound, slots = bind_probe(image, leaf)
        self.assertEqual(slots, (0x2103, 0x2110))
        lower(image, bound)
        cases = list(probe_cases(image, bound, slots))
        for slot in range(2):
            self.assertTrue({(a, w) for a in (16, 17, 18) for w in (16, 17, 18)}
                            <= {(a, words[slot]) for a, _, _, words in cases})

    def test_overlap_and_reserved_addresses_are_blockers(self):
        for body in ("ad ff 1f", "ad ff ff", "ad 01 20 8d 00 20", "ad 00 20 8e 01 20"):
            with self.subTest(body=body), self.assertRaises(UnsupportedLeaf):
                bind_probe(*fixture(body))

    def test_unsaved_a_requires_known_direct_page(self):
        image, leaf = fixture("85 0c", "7b 69 f2 ff 5b")
        lower(image, leaf)
        with self.assertRaisesRegex(UnsupportedLeaf, "direct page"):
            lower(image, replace(leaf, probe=False))
        with self.assertRaisesRegex(UnsupportedLeaf, "external DP"):
            lower(*fixture("85 0e", "7b 69 f2 ff 5b"))

    def test_index_must_be_checked_on_every_path(self):
        # CPX #4; BCS done; LDA $C00100,X. Last legal word uses bytes 3 and 4.
        image, leaf = fixture("e0 04 00 b0 04 bf 00 01 c0")
        lower(image.ljust(0x105, b"\0"), leaf)
        with self.assertRaisesRegex(UnsupportedLeaf, "escapes HiROM"):
            lower(image.ljust(0x104, b"\0"), leaf)
        # BEQ jumps around CPX to the branch itself, invalidating its proof.
        image, leaf = fixture("f0 03 e0 04 00 b0 04 bf 00 01 c0")
        with self.assertRaisesRegex(UnsupportedLeaf, "escapes HiROM"):
            lower(image.ljust(0x105, b"\0"), leaf)

    def test_probe_cannot_read_patched_short_call_loop(self):
        image, leaf = fixture("a2 00 00 bf 50 81 c1")
        leaf = replace(leaf, start=leaf.start+65536, end=leaf.end+65536)
        image = (bytes(65536)+image).ljust(0x20000, b"\0")
        with self.assertRaisesRegex(UnsupportedLeaf, "probe shim"):
            lower(image, leaf)

    def test_unowned_frame_requires_two_patterns_and_private_memory(self):
        image, _ = fixture("86 02 a5 02")
        calls = b"\x20\x00\x00"
        self.assertEqual(list(isolated_frames(image+calls, {})), [])
        self.assertEqual(list(isolated_frames(image+calls*2, {12: 12})), [])
        self.assertEqual(len(list(isolated_frames(image+calls*2, {}))), 1)
        absolute, _ = fixture("ad 00 20")
        self.assertEqual(list(isolated_frames(absolute+calls*2, {})), [])

    def test_rectangular_comparisons_include_boundary(self):
        image, leaf = fixture("c9 12 00 b0 05 e0 13 00 b0 00")
        self.assertEqual(decode(image, leaf)[0][3], 18)
        self.assertTrue({(a, x) for a in range(19) for x in range(20)}
                        <= set(input_pairs(image, leaf)))
