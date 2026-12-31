import ctypes
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.port.earthbound_profile import analyze
from tools.port.reset_contracts import verified_images

ROOT = Path(__file__).resolve().parents[2]


class SpriteMode(ctypes.Structure):
    _fields_ = [("small_shape", ctypes.c_uint8),
                ("small_size", ctypes.c_uint8),
                ("large_shape", ctypes.c_uint8),
                ("large_size", ctypes.c_uint8),
                ("name_select", ctypes.c_uint8),
                ("source_base_word", ctypes.c_uint16)]

class SpriteRequest(ctypes.Structure):
    _fields_ = [("x", ctypes.c_uint16), ("y", ctypes.c_uint16),
                ("attr2", ctypes.c_uint16), ("size", ctypes.c_uint8)]

class SpriteState(ctypes.Structure):
    _fields_ = [("source_obsel", ctypes.c_uint8), ("mode", SpriteMode)]


class SpriteHalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        so = Path(cls.tmp.name) / "sprite.so"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-shared", "-fPIC", str(ROOT / "port/eb_sprite.c"),
                        "-I", str(ROOT / "port"), "-o", str(so)], check=True)
        cls.lib = ctypes.CDLL(str(so))
        cls.lib.eb_sprite_mode_decode.argtypes = [ctypes.c_uint8,
                                                   ctypes.POINTER(SpriteMode)]
        cls.lib.eb_sprite_mode_decode.restype = ctypes.c_uint32
        cls.lib.eb_sprite_native_configure.argtypes = [ctypes.POINTER(SpriteState),
                                                        ctypes.c_uint8]
        cls.lib.eb_sprite_native_configure.restype = ctypes.c_uint32
        cls.lib.eb_sprite_oam_record.argtypes = [ctypes.POINTER(SpriteMode),
                                                  ctypes.POINTER(SpriteRequest),
                                                  ctypes.POINTER(ctypes.c_uint16)]
        cls.lib.eb_sprite_oam_record.restype = ctypes.c_uint32

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_patched_value_decodes_to_native_size_pair(self):
        mode = SpriteMode()
        self.assertEqual(self.lib.eb_sprite_mode_decode(0x62, ctypes.byref(mode)), 1)
        self.assertEqual((mode.small_shape, mode.small_size,
                          mode.large_shape, mode.large_size), (0, 1, 0, 2))
        self.assertEqual((mode.name_select, mode.source_base_word), (0, 0x4000))
        self.assertEqual(self.lib.eb_sprite_mode_decode(0x61, ctypes.byref(mode)), 1)
        self.assertEqual((mode.small_size, mode.large_size), (1, 2))
        self.assertEqual(mode.source_base_word, 0x2000)

    def test_native_binding_preserves_ordered_state_and_rejects_atomically(self):
        state = SpriteState(0x55, SpriteMode(7, 7, 7, 7, 7, 0x7777))
        self.assertEqual(self.lib.eb_sprite_native_configure(ctypes.byref(state), 0x61), 1)
        self.assertEqual(state.source_obsel, 0x61)
        self.assertEqual((state.mode.small_shape, state.mode.small_size,
                          state.mode.large_shape, state.mode.large_size,
                          state.mode.name_select, state.mode.source_base_word),
                         (0, 1, 0, 2, 0, 0x2000))
        before = bytes(state)
        self.assertEqual(self.lib.eb_sprite_native_configure(ctypes.byref(state), 0x63), 0)
        self.assertEqual(bytes(state), before)

    def test_both_verified_patches_have_identical_source_contract(self):
        try:
            images = list(verified_images())
        except FileNotFoundError as exc:
            self.skipTest(f"patched ROM files absent: {exc.filename}")
        for game, image in images:
            with self.subTest(game=game):
                self.assertEqual(image[0x43:0x4a],
                                 bytes.fromhex("a9 62 00 22 92 8d c0"))
                self.assertEqual(image[0x196b:0x1972],
                                 bytes.fromhex("a9 62 00 22 92 8d c0"))
                self.assertEqual(image[0x8d92:0x8d9c],
                                 bytes.fromhex("08 e2 20 8d 0e 00 8f 01 21 00"))
                graph = analyze(image)
                for pc in (0x46, 0x196e):
                    call = graph.insns[pc]
                    self.assertEqual((call.mnem, call.m, call.x, call.target),
                                     ("JSL", False, False, 0x8d92))
                self.assertEqual((graph.insns[0x8d95].mnem,
                                  graph.insns[0x8d95].m,
                                  graph.insns[0x8d98].m),
                                 ("STA", True, True))

    def test_oam_records_match_independent_expected_words_and_guard(self):
        mode = SpriteMode()
        self.assertEqual(self.lib.eb_sprite_mode_decode(0x62, ctypes.byref(mode)), 1)
        cases = ((0, 17, 29, 0xA955, (29, 0x4011, 0xA955, 0)),
                 (1, 511, 255, 0x6FFE, (255, 0x81FF, 0x6FFE, 0)))
        for size, x, y, attr2, expected in cases:
            out = (ctypes.c_uint16 * 6)(0xA55A, 0, 0, 0, 0, 0x5AA5)
            request = SpriteRequest(x, y, attr2, size)
            ok = self.lib.eb_sprite_oam_record(ctypes.byref(mode),
                                               ctypes.byref(request),
                                               ctypes.cast(ctypes.byref(out, 2),
                                                           ctypes.POINTER(ctypes.c_uint16)))
            self.assertEqual(ok, 1)
            self.assertEqual(tuple(out[1:5]), expected)
            self.assertEqual((out[0], out[5]), (0xA55A, 0x5AA5))

    def test_unproven_size_and_invalid_oam_reject_without_mutation(self):
        mode = SpriteMode()
        original = SpriteMode(7, 7, 7, 7, 7, 0x7777)
        ctypes.memmove(ctypes.byref(mode), ctypes.byref(original), ctypes.sizeof(mode))
        for select in set(range(256)) - {0x61, 0x62}:
            self.assertEqual(self.lib.eb_sprite_mode_decode(select, ctypes.byref(mode)), 0)
            self.assertEqual(bytes(mode), bytes(original))
        self.assertEqual(self.lib.eb_sprite_mode_decode(0x62, ctypes.byref(mode)), 1)
        out = (ctypes.c_uint16 * 4)(0x1111, 0x2222, 0x3333, 0x4444)
        before = bytes(out)
        bad = ((2, 0, 0, 0), (0, 512, 0, 0), (0, 0, 256, 0))
        for size, x, y, attr2 in bad:
            request = SpriteRequest(x, y, attr2, size)
            self.assertEqual(self.lib.eb_sprite_oam_record(
                ctypes.byref(mode), ctypes.byref(request),
                out), 0)
            self.assertEqual(bytes(out), before)


if __name__ == "__main__":
    unittest.main()
