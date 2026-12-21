"""不用下载器也能检查初始化表, 键鼠事件和镜像校验."""

from datetime import datetime
from pathlib import Path
import struct
import tempfile
import unittest

import firmware
import inputs
import pcctl


class Dummy:
    def __init__(self):
        self.control = 0
        self.mem = {}
        self.init = []

    def status(self):
        return 15

    def register(self, addr, val=None):
        if addr == 0:
            if val is not None:
                self.control = val
            return (31250000 << 32) | self.control
        if addr == 5:
            if val:
                self.lines = val
            return 0
        raise AssertionError(addr)

    def registers(self, pairs):
        self.init = list(pairs)
        self.register(*self.init[-1])

    def write(self, addr, data):
        self.mem[addr] = data

    def read(self, addr, length):
        return self.mem.get(addr, bytes(length))


class HostTest(unittest.TestCase):
    def test_cmos(self):
        now = datetime(2026, 12, 21, 23, 28, 51)
        table = firmware.cmos((1024, 16, 63), 128, False, now)
        self.assertEqual(table[:6:2], bytes.fromhex("51 28 23"))
        self.assertEqual(sum(table[16:46]), struct.unpack_from(">H", table, 46)[0])
        self.assertEqual(struct.unpack_from("<H", table, 52)[0], 112 * 16)
        self.assertEqual(table[0x2d], 0)

    def test_capacity(self):
        with self.assertRaises(ValueError):
            list(firmware.setup(31250000, 32, (1024, 16, 63)))
        table = list(firmware.setup(31250000, 32, (1024, 16, 63), False, True))
        self.assertEqual(table[-1], (0, 0x2007))
        self.assertEqual(dict(table)[0x305], 1032192)
        self.assertEqual(dict(table)[0x306], 0)

    def test_boot(self):
        dev = Dummy()
        pcctl.boot(dev, verify=True)
        self.assertEqual(dev.control, 0x2003)
        self.assertEqual(dev.mem[0xf0000], firmware.BIOS.read_bytes())
        self.assertEqual(dev.mem[firmware.FD_BASE][510:512], b"\x55\xaa")
        self.assertEqual(len([v for a, v in dev.init if a == 0x300]), 128)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ide.img"
            path.write_bytes(bytes(65536) + bytes([78]) * 512)
            pcctl.boot(dev, floppy=None, hdd=path, verify=True)
            self.assertEqual(dev.lines, (32 * 1048576 + 516096) // 16)
            self.assertEqual(dev.mem[(32 << 20) + 65536], bytes([78]) * 512)

    def test_input(self):
        self.assertEqual(bytes(inputs.keycodes(["ctrl", "alt", "del"])),
                         bytes.fromhex("14 11 e0 71 e0 f0 71 f0 11 f0 14"))
        for chord in inputs.text_keys("".join(chr(c) for c in range(32, 127))):
            self.assertTrue(list(inputs.keycodes(chord)))
        self.assertEqual(list(inputs.mouse_packets(-1, 130, 1)), [[57, 255, 129], [41, 0, 253]])


if __name__ == "__main__":
    unittest.main()
