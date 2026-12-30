import unittest

from tools.port.check_audio import reference


SAMPLES = 304
LENGTH = 256 << 16


def lcg_pcm(voice):
    # Synthetic probe uses one LCG stream seeded at 1, consumed in voice order.
    # Each voice takes 256 samples.
    seed = 1
    # advance past previous voices
    for _ in range(voice * 256):
        seed = (1664525 * seed + 1013904223) & 0xFFFFFFFF
    pcm = []
    for _ in range(256):
        seed = (1664525 * seed + 1013904223) & 0xFFFFFFFF
        pcm.append(((seed >> 24) ^ 128) - 128)
    return pcm


def clip_byte(value):
    # Signed PCM quantization: arithmetic shift by 8, then saturate to int8.
    quantized = value >> 8
    if quantized < -128:
        quantized = -128
    elif quantized > 127:
        quantized = 127
    return quantized & 0xFF


class AudioReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pcm = [lcg_pcm(v) for v in range(8)]
        cls.steps = [32768 + 7439 * v for v in range(8)]
        cls.left_gains = [72 - 8 * v for v in range(8)]
        cls.right_gains = [16 + 8 * v for v in range(8)]

    def oracle_frame(self, mode, frame):
        # Stateful 16.16 phase accumulator per voice, advanced sequentially from
        # frame 0 to the requested frame (no direct frame-index formula).
        phases = [0] * 8
        left = [0] * SAMPLES
        right = [0] * SAMPLES
        for frame_index in range(frame + 1):
            frame_left = [0] * SAMPLES
            frame_right = [0] * SAMPLES
            for i in range(SAMPLES):
                for v in range(8):
                    sample = self.pcm[v][phases[v] >> 16]
                    if mode != 2:
                        frame_left[i] += sample * self.left_gains[v]
                    if mode != 1:
                        frame_right[i] += sample * self.right_gains[v]
                    step = self.steps[v]
                    if phases[v] >= LENGTH - step:
                        phases[v] = phases[v] - (LENGTH - step)
                    else:
                        phases[v] = phases[v] + step
            left, right = frame_left, frame_right
        if mode == 4:
            # Average raw mixes before quantization, not already-rounded streams.
            mono = [((l + r) // 2) for l, r in zip(left, right)]
            return bytes(clip_byte(v) for v in mono), bytes(clip_byte(v) for v in right)
        return bytes(clip_byte(v) for v in left), bytes(clip_byte(v) for v in right)

    def assert_frame_bytes(self, mode, frame):
        expected = self.oracle_frame(mode, frame)
        actual = reference(mode, frame)
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual[0]), SAMPLES)
        self.assertEqual(len(actual[1]), SAMPLES)

    def test_frames_0_1_2_63_all_modes_every_byte(self):
        for mode in (1, 2, 3, 4):
            for frame in (0, 1, 2, 63):
                with self.subTest(mode=mode, frame=frame):
                    self.assert_frame_bytes(mode, frame)

    def test_unused_side_is_silent(self):
        for frame in (0, 1, 2, 63):
            left, right = reference(1, frame)
            self.assertEqual(right, bytes(SAMPLES))
            self.assertNotEqual(left, bytes(SAMPLES))
            left, right = reference(2, frame)
            self.assertEqual(left, bytes(SAMPLES))
            self.assertNotEqual(right, bytes(SAMPLES))

    def test_signed_conversion_and_negative_rounding(self):
        # LCG top-byte conversion is signed -128..127 (not unsigned 0..255).
        all_pcm = [s for voice in self.pcm for s in voice]
        self.assertLess(min(all_pcm), 0)
        self.assertGreater(max(all_pcm), 0)
        self.assertTrue(all(-128 <= s <= 127 for s in all_pcm))
        # Negative rounding is arithmetic (toward -inf), not truncation toward zero.
        self.assertEqual(clip_byte(-1), 0xFF)      # -1 >> 8 == -1
        self.assertEqual(clip_byte(-256), 0xFF)    # -256 >> 8 == -1
        self.assertEqual(clip_byte(-257), 0xFE)    # -257 >> 8 == -2
        self.assertEqual(clip_byte(255), 0x00)     # 255 >> 8 == 0
        self.assertEqual(clip_byte(-32768), 0x80)  # saturates to -128

    def test_mono_averages_before_quantization(self):
        # A case where averaging raw sums differs from averaging already-quantized
        # stereo streams: left=511 (q=1), right=1 (q=0), raw avg=256 (q=1).
        left_raw = 511
        right_raw = 1
        mono_raw_quantized = ((left_raw + right_raw) // 2) >> 8
        separate_quantized_avg = (left_raw >> 8) + (right_raw >> 8)
        separate_quantized_avg = separate_quantized_avg // 2
        self.assertEqual(mono_raw_quantized, 1)
        self.assertEqual(separate_quantized_avg, 0)
        self.assertNotEqual(mono_raw_quantized, separate_quantized_avg)

        for frame in (0, 1, 2, 63):
            _left, right = reference(3, frame)
            mono, mono_right = reference(4, frame)
            # reference() returns the original right sum as channel 1 for mode 4.
            self.assertEqual(mono_right, right)
            oracle_mono, _ = self.oracle_frame(4, frame)
            self.assertEqual(mono, oracle_mono)


if __name__ == "__main__":
    unittest.main()
