import struct
import unittest

from tools.port.compile_queue import opening_scripts
from tools.port.native_leaf import UnsupportedLeaf


def make_image(size=0x100000):
    return bytearray(size)


def put_script_entry(image, offset, ptr, flag):
    struct.pack_into("<IH", image, 0xF0000 + offset, ptr, flag)


def put_bytes(image, addr, data):
    start = addr - 0xC00000
    image[start:start + len(data)] = data


def valid_ebbr(image=None):
    image = make_image() if image is None else image
    entry = 0xC10000
    put_script_entry(image, 0xE48, entry, 0x8313)
    put_bytes(image, entry, bytes.fromhex("06 11 03 ac a8 f6 00 04 3c 03 1f 03"))
    return image, entry


def valid_ebgsb(image=None, wait=0x05):
    image = make_image() if image is None else image
    entry = 0xC10100
    target = 0xC10200
    put_script_entry(image, 0x615, entry, 0)
    put_script_entry(image, 0x4DA, 0, 0)
    put_bytes(image, entry, bytes.fromhex("06 d1 00 2f 99 c9 00 06 05 02 2f 99 c9 00 1f 63"))
    put_bytes(image, 0xC9992F, b"\x02")
    put_bytes(image, entry + 20, b"\x02")
    struct.pack_into("<I", image, entry - 0xC00000 + 16, target)
    put_bytes(image, target, bytes([0x10, wait]))
    put_bytes(
        image,
        target + 2,
        bytes.fromhex("04 05 02 1f e1 10 03 1e 06 d5 01 2f 99 c9 00 04 dc 01 04 0b 00 02"),
    )
    return image, entry, target


class OpeningScriptsTests(unittest.TestCase):
    def test_ebbr_valid_synthetic(self):
        image, entry = valid_ebbr()
        self.assertEqual(opening_scripts("ebbr", image), {"lamp_script": entry})

    def test_ebbr_wrong_gate_rejected(self):
        image, entry = valid_ebbr()
        put_script_entry(image, 0xE48, entry, 0x8312)  # wrong gate flag
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebbr", image)

    def test_ebbr_malformed_condition_opcode_rejected(self):
        image, _entry = valid_ebbr()
        # Corrupt the leading condition opcode (06 -> 07).
        put_bytes(image, 0xC10000, bytes.fromhex("07 11 03 ac a8 f6 00 04 3c 03 1f 03"))
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebbr", image)

    def test_ebbr_malformed_enqueue_opcode_rejected(self):
        image, _entry = valid_ebbr()
        # Corrupt trailing enqueue opcode/operand (1f 03 -> 1f 04).
        put_bytes(image, 0xC10000, bytes.fromhex("06 11 03 ac a8 f6 00 04 3c 03 1f 04"))
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebbr", image)

    def test_ebgsb_valid_synthetic_wait_is_reported(self):
        image, _entry, target = valid_ebgsb(wait=0x05)
        self.assertEqual(
            opening_scripts("ebgsb", image),
            {"light_script": target, "light_wait": 0x05},
        )

    def test_ebgsb_wait_operand_changes_reported_wait(self):
        image_a, _entry, target = valid_ebgsb(wait=0x05)
        image_b, _entry2, target2 = valid_ebgsb(wait=0x3C)
        a = opening_scripts("ebgsb", image_a)
        b = opening_scripts("ebgsb", image_b)
        self.assertEqual(a["light_script"], target)
        self.assertEqual(b["light_script"], target2)
        self.assertEqual(a["light_wait"], 0x05)
        self.assertEqual(b["light_wait"], 0x3C)
        # Only the wait operand differs.
        self.assertEqual(image_a[: target - 0xC00000 + 1], image_b[: target2 - 0xC00000 + 1])
        self.assertEqual(image_a[target - 0xC00000 + 2 :], image_b[target2 - 0xC00000 + 2 :])

    def test_ebgsb_nonzero_return_script_rejected(self):
        image, _entry, _target = valid_ebgsb()
        put_script_entry(image, 0x4DA, 0xC1AAAA, 0)  # nonzero return script pointer
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebgsb", image)

    def test_ebgsb_wrong_return_gate_rejected(self):
        image, _entry, _target = valid_ebgsb()
        put_script_entry(image, 0x4DA, 0, 1)  # wrong gate for return script slot
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebgsb", image)

    def test_ebgsb_malformed_condition_opcode_rejected(self):
        image, entry, _target = valid_ebgsb()
        # First opcode should be 06 (condition); mutate to 07.
        put_bytes(image, entry, bytes.fromhex("07 d1 00 2f 99 c9 00 06 05 02 2f 99 c9 00 1f 63"))
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebgsb", image)

    def test_ebgsb_malformed_enqueue_opcode_rejected(self):
        image, entry, _target = valid_ebgsb()
        # Final enqueue is 1f 63; mutate to 1f 64.
        put_bytes(image, entry, bytes.fromhex("06 d1 00 2f 99 c9 00 06 05 02 2f 99 c9 00 1f 64"))
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebgsb", image)

    def test_ebgsb_invalid_queued_target_rejected(self):
        image, entry, target = valid_ebgsb()
        # Target must begin with 0x10.
        put_bytes(image, target, bytes([0x11, 0x05]))
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebgsb", image)

    def test_ebgsb_wrong_delayed_effect_rejected(self):
        image, _entry, target = valid_ebgsb()
        # Corrupt delayed effect payload at target+2.
        bad = bytes.fromhex("04 05 02 1f e1 10 03 1e 06 d5 01 2f 99 c9 00 04 dc 01 04 0b 00 03")
        put_bytes(image, target + 2, bad)
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebgsb", image)

    def test_ebgsb_wrong_entry_gate_rejected(self):
        image, entry, _target = valid_ebgsb()
        put_script_entry(image, 0x615, entry, 1)  # wrong gate
        with self.assertRaises(UnsupportedLeaf):
            opening_scripts("ebgsb", image)


if __name__ == "__main__":
    unittest.main()
