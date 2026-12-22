"""用小盘覆盖压缩, 去重, 页表和允许补零的末柱面."""
import hashlib
from pathlib import Path
import random
import struct
import tempfile
import unittest

import packed
from packed import PAGE, ZERO, Volume


class DDR:
    def __init__(self, vol):
        self.vol = vol
        self.ram = bytearray(vol.path.read_bytes()+bytes(4*PAGE))
        self.reg = {0: vol.ram<<8|35, 3: 0, 14: packed.IDENT<<88 | vol.config(), 15: 0}
        self.on_read = None

    def register(self, addr):
        return self.reg[addr]

    def read(self, addr, size):
        if self.on_read:
            self.on_read()
        pos = addr-self.vol.base
        assert pos >= 0 and pos+size <= len(self.ram) and not (addr|size)&15
        return self.ram[pos:pos+size]

    def change(self, index, i, data):
        slot = self.vol.first+i
        pos = slot*PAGE-self.vol.base
        struct.pack_into("<I", self.ram, PAGE+4*index, slot<<8)
        self.ram[pos:pos+PAGE] = data
        self.reg[14] = packed.IDENT<<88 | self.vol.config(slot+1)
        self.reg[15] += 256<<96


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

    def test_changes(self):
        vol = self.build()
        board = DDR(vol)
        self.assertEqual(vol.current_cursor(board, True), vol.first)
        board.change(5, 0, b"Z"*1024+bytes(3072))
        board.change(3, 1, ZERO)
        board.change(1, 2, b"C"*PAGE)
        self.assertEqual(packed.counters(board)["writes"], 768)
        self.assertEqual(vol.current_cursor(board), vol.first+3)
        self.assertEqual(vol.save(board, self.out), 3)
        self.assertEqual(self.out.read_bytes(), ZERO+b"C"*PAGE+self.block+ZERO+b"P"*PAGE+b"Z"*1024)
        # 客机在原文件结尾之后的虚拟扇区写入, 重启后也要能找回来.
        board.change(6, 3, b"\x01"+bytes(PAGE-1))
        board.reg[0] = board.reg[15] = 0
        board.reg[14] = packed.IDENT<<88
        self.assertEqual(vol.current_cursor(board), vol.first+4)
        self.out.unlink()
        self.assertEqual(vol.save(board, self.out), 4)
        self.assertEqual(self.out.read_bytes()[PAGE*6:], b"\x01"+bytes(511))
        self.assertEqual(self.src.read_bytes(), self.data)

    def test_bad_changes(self):
        vol = self.build()
        for i, word in ((13, (vol.first+1)<<8), (vol.pages, vol.first<<8),
                        (0, 0x01000000 | vol.first<<8), (1, vol.lower<<8), (3, vol.first<<8|1)):
            board = DDR(vol)
            struct.pack_into("<I", board.ram, PAGE+4*i, word)
            with self.subTest(i=i, word=word), self.assertRaises(ValueError):
                vol.current_cursor(board)
        board = DDR(vol)
        board.change(1, 0, ZERO)
        board.change(2, 0, ZERO)
        with self.assertRaisesRegex(ValueError, "重复"):
            vol.current_cursor(board)
        board = DDR(vol)
        board.reg[14] += 1<<32
        with self.assertRaisesRegex(IOError, "配置"):
            vol.current_cursor(board)
        board.reg[14] |= 4<<72
        with self.assertRaisesRegex(IOError, "已用完"):
            vol.current_cursor(board)
        board = DDR(vol)
        board.ram[vol.offset+4] ^= 1
        with self.assertRaisesRegex(IOError, "回读"):
            vol.current_cursor(board, True)
        board.ram[0] ^= 1
        with self.assertRaisesRegex(ValueError, "不同"):
            vol.current_cursor(board)
        board = DDR(vol)
        board.on_read = lambda: board.reg.update({15: 1<<96})
        with self.assertRaisesRegex(IOError, "写过盘"):
            vol.save(board, self.out)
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
