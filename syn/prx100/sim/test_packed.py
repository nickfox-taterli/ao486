"""用小盘覆盖压缩, 去重, 页表和允许补零的末柱面."""
import hashlib
from pathlib import Path
import random
import struct
import tempfile
import unittest

import packed
from packed import PAGE, ZERO, Volume


class Disk(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root/"raw.img"
        self.dest = self.root/"volume.p4k"
        self.out = self.root/"out.img"
        self.block = random.Random(486).randbytes(PAGE)
        self.data = ZERO + b"P"*PAGE + self.block*2 + b"P"*PAGE + bytes(1024)
        self.src.write_bytes(self.data)
        self.chs = (4, 16, 63)

    def build(self):
        packed.create(self.src, self.dest, 20, self.chs)
        return Volume(self.dest)

    def test_build(self):
        vol = self.build()
        self.assertEqual(vol.meta["unique"], 2)
        self.assertEqual(vol.meta["size"], len(self.data))
        self.assertEqual(vol.meta["free"], 0)
        self.assertEqual(vol.meta["sha256"], hashlib.sha256(self.data).hexdigest())
        self.assertEqual((vol.pages, vol.offset, vol.lower, vol.first), (504, 8192, 5122, 5124))
        zero, comp, raw, raw2, comp2, tail = struct.unpack_from("<6I", vol.table)
        self.assertEqual((zero, tail), (0, 0))
        self.assertEqual((comp, raw), (comp2, raw2))
        self.assertGreater(comp>>24, 0)
        self.assertEqual(raw>>24, 0)
        self.assertEqual(comp & 0xffffff, vol.lower<<8)
        self.assertEqual(raw, (vol.lower<<8)+(comp>>24))
        self.assertEqual(vol.config(), (503<<48)|(5124<<32)|(5124<<16)|5122)
        vol.unpack(self.out)
        self.assertEqual(self.out.read_bytes(), self.data)
        with self.assertRaises(FileExistsError):
            vol.unpack(self.src)
        with self.assertRaises(FileExistsError):
            self.build()

    def test_zero(self):
        self.src.write_bytes(bytes(512))
        vol = self.build()
        self.assertEqual(vol.lower, vol.first)
        vol.unpack(self.out)
        self.assertEqual(self.out.read_bytes(), bytes(512))

    def test_range(self):
        self.assertEqual(packed.layout(16, (32768, 16, 16)), (1<<20, 4198400))
        for ram, chs in ((15, self.chs), (225, self.chs), (16, (65536, 1, 1)),
                         (32, (32769, 16, 16)), (33, (1, 0, 1)), (33, (1, 16, 64))):
            with self.subTest(ram=ram, chs=chs), self.assertRaises(ValueError):
                packed.layout(ram, chs)
        with self.assertRaises(ValueError):
            packed.create(self.src, self.dest, chs=(1, 1, 1))
        vol = self.build()
        for bad in (vol.first-1, packed.FD_BASE//PAGE+1):
            with self.assertRaises(ValueError):
                vol.config(bad)

    def test_errors(self):
        vol = self.build()
        for index in (0, PAGE, vol.offset+16):
            disk = bytearray(self.dest.read_bytes())
            disk[index] ^= 1
            self.out.write_bytes(disk)
            with self.subTest(index=index), self.assertRaises(ValueError):
                Volume(self.out)
        self.out.unlink()
        vol.table = struct.pack("<I", 123)+vol.table[4:]
        with self.assertRaisesRegex(ValueError, "越界"):
            vol.unpack(self.out)
        self.assertFalse(self.out.exists())
        vol = Volume(self.dest)
        vol.table = bytes(len(vol.table))
        with self.assertRaisesRegex(ValueError, "不同"):
            vol.unpack(self.out)
        self.assertFalse(self.out.exists())

    def test_fat32(self):
        # 两份 FAT 里只占用 2 和 4 号簇. 3 号簇有旧数据, 最后一簇也要清掉.
        count = 65525
        length = count+32+2*512
        data = bytearray((length+1)*512)
        data[450] = 12
        struct.pack_into("<II", data, 454, 1, length)
        data[510:512] = data[1022:1024] = b"\x55\xaa"
        struct.pack_into("<HBHB", data, 512+11, 512, 1, 32, 2)
        struct.pack_into("<II", data, 512+32, length, 512)
        for first in (33, 545):
            struct.pack_into("<IIIII", data, first*512, 0xffffff8, 0xfffffff, 0xfffffff, 0, 0xfffffff)
        start = 1057*512
        data[start:start+1536] = b"A"*1536
        data[-512:] = b"B"*512
        self.src.write_bytes(data)
        packed.create(self.src, self.dest, fat32=True)
        vol = Volume(self.dest)
        self.assertEqual(vol.meta["free"], (count-2)*512)
        self.assertEqual(self.src.read_bytes(), data)
        vol.unpack(self.out)
        data[start+512:start+1024] = data[-512:] = bytes(512)
        self.assertEqual(self.out.read_bytes(), data)
        data[33*512] ^= 1
        with self.assertRaisesRegex(ValueError, "不一致"):
            packed.scrub(data)


if __name__ == "__main__":
    unittest.main()
