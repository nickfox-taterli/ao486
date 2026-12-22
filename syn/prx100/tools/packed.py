"""给 PRX100 的压缩盘控制器准备 DDR 数据, 从页表还原 IDE 盘."""
import argparse
import ctypes
import hashlib
import json
import math
import mmap
from pathlib import Path
import struct

from firmware import FD_BASE, geometry


PAGE = 4096
ZERO = bytes(PAGE)
MAGIC = b"AO486-DDR-LZ4-1\n"
IDENT = 0x5041434b01
MASK = (1 << 68)-1
FAULTS = ("正常", "配置无效", "LBA 越界", "页表越界", "可写区已用完",
          "解压失败", "压缩数据太短", "压缩页末尾不符")


def info(board, *, healthy=True):
    word = board.register(14)
    if word >> 88 != IDENT:
        raise RuntimeError("请先下载带压缩盘的整机位流, 见 make program-packed")
    fault = (word >> 72) & 255
    if healthy and fault:
        reason = FAULTS[fault] if fault < len(FAULTS) else f"未知错误 {fault}"
        raise IOError(f"压缩盘停机, {reason}")
    return word


def counters(board):
    word = info(board, healthy=False)
    stats = board.register(15)
    first, cursor = word >> 16 & 65535, word >> 32 & 65535
    return dict(state=word >> 68 & 15, fault=word >> 72 & 255, pages=(word >> 48 & 0xfffff)+1,
                used=cursor-first, free=FD_BASE//PAGE-cursor, maps=stats & 0xffffffff,
                inflates=stats >> 32 & 0xffffffff, reads=stats >> 64 & 0xffffffff, writes=stats >> 96)


class Codec:
    def __init__(self):
        # 用无帧头的独立块, FPGA 不需要保存前一块的字典.
        library = ctypes.CDLL("liblz4.so.1")
        self.encode = library.LZ4_compress_HC
        self.decode = library.LZ4_decompress_safe_partial
        for func in (self.encode, self.decode):
            func.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
            func.restype = ctypes.c_int
        self.temp = ctypes.create_string_buffer(PAGE+256)

    def compress(self, data):
        if len(data) != PAGE:
            raise ValueError("输入不是完整的 4 KiB 页")
        n = self.encode(data, self.temp, PAGE, len(self.temp), 10)
        if n <= 0:
            raise ValueError("压缩失败")
        if n > PAGE-16:
            return data
        return self.temp[:n]+bytes(-n % 16)

    def expand(self, data):
        if len(data) == PAGE:
            return data
        if self.decode(data, self.temp, len(data), PAGE, PAGE) != PAGE:
            raise ValueError("压缩页解不开")
        return self.temp[:PAGE]


def fat32_free(data):
    # 只在显式指定时把空闲簇看成零. 保留所有分区, 目录项, 簇号和文件内容.
    def u32(pos):
        return struct.unpack_from("<I", data, pos)[0]

    start = u32(454)*512
    length = u32(458)*512
    if (data[510:512] != b"\x55\xaa" or data[450] not in (11,12) or start < 512 or
            start+length > len(data) or length < 512 or any(data[i] for i in (466,482,498))):
        raise ValueError("需要一张只有一个 FAT32 主分区的 MBR 盘")
    bpb = data[start:start+512]
    cluster = bpb[13]
    reserved = int.from_bytes(bpb[14:16], "little")
    total, fat_sectors = struct.unpack_from("<II", bpb, 32)
    if (bpb[510:512] != b"\x55\xaa" or bpb[11:13] != b"\x00\x02" or
            not cluster or cluster&(cluster-1) or not reserved or bpb[16] != 2 or
            bpb[17:21] != bytes(4) or bpb[22:24] != bytes(2) or bpb[40]&128 or
            total*512 > length or total <= reserved+2*fat_sectors):
        raise ValueError("FAT32 引导扇区或分区大小不对")
    count = (total-reserved-2*fat_sectors)//cluster
    size = fat_sectors*512
    first = start+reserved*512
    area = first+2*size
    if count < 65525 or (count+2)*4 > size or data[first:first+size] != data[first+size:area]:
        raise ValueError("FAT32 簇数不对或两份分配表不一致")
    begin = None
    for i in range(count+1):
        if i != count and u32(first+8+4*i) & 0xfffffff == 0:
            if begin is None:
                begin = i
        elif begin is not None:
            yield area+begin*cluster*512, area+i*cluster*512
            begin = None


def scrub(data):
    skipped = 0
    for first, stop in fat32_free(data):
        # 跳过本来就是零的部分, 别为了清空一个稀疏文件把整张盘都复制到内存.
        for pos in range(first, stop, 1<<20):
            n = min(1<<20, stop-pos)
            if data[pos:pos+n].count(0) != n:
                data[pos:pos+n] = bytes(n)
            skipped += n
    return skipped


def layout(ram, chs):
    if (not 16 <= ram <= 224 or len(chs) != 3 or not 1 <= chs[0] <= 65535 or
            not 1 <= chs[1] <= 16 or not 1 <= chs[2] <= 63 or math.prod(chs) > 1<<23):
        raise ValueError("内存须为 16 到 224 MiB, 盘的 CHS 总容量不能超过 4 GiB")
    pages = (math.prod(chs)+7)//8
    # 先放一页说明, 再按每个逻辑页 4 字节建表, 实际数据也从整页开始.
    return pages, PAGE + ((pages+1023)//1024)*PAGE


def create(source, dest, ram=32, chs=None, fat32=False):
    chs = geometry(source, chs)
    pages, offset = layout(ram, chs)
    base = ram<<20
    table = bytearray(offset-PAGE)
    codec = Codec()
    known = {ZERO: 0}
    with source.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_COPY) as disk:
        meta = dict(ram=ram, chs=chs, size=len(disk), free=scrub(disk) if fat32 else 0,
                    sha256=hashlib.sha256(disk).hexdigest())
        with dest.open("x+b") as out:
            try:
                out.seek(offset)
                for i in range((len(disk)+PAGE-1)//PAGE):
                    chunk = disk[i*PAGE:i*PAGE+PAGE].ljust(PAGE, b"\0")
                    if chunk not in known:
                        raw = codec.compress(chunk)
                        if base+out.tell()+len(raw) > FD_BASE:
                            raise ValueError("压缩后仍超出 DDR 空间, 需要减小客机内存或使用主机供盘")
                        # 长度 256 行刚好回绕到 0, 解码器把它识别为原样存储.
                        known[chunk] = ((len(raw)//16 & 255)<<24) | ((base+out.tell())>>4)
                        out.write(raw)
                    struct.pack_into("<I", table, i*4, known[chunk])
                out.write(bytes(-out.tell() % PAGE))
                meta["stored"] = out.tell()
                meta["unique"] = len(known)-1
                out.seek(PAGE)
                out.write(table)
                out.seek(PAGE)
                digest = hashlib.sha256()
                while block := out.read(1<<20):
                    digest.update(block)
                meta["payload"] = digest.hexdigest()
                out.seek(0)
                out.write((MAGIC+json.dumps(meta).encode()).ljust(PAGE, b"\0"))
            except BaseException:
                dest.unlink()
                raise
    return meta


class Volume:
    def __init__(self, path):
        self.path = path
        with path.open("rb") as f:
            self.header = f.read(PAGE)
            if not self.header.startswith(MAGIC):
                raise ValueError("不是本工程的压缩盘")
            self.meta = m = json.loads(self.header[len(MAGIC):].rstrip(b"\0"))
            self.ram = m["ram"]
            self.chs = tuple(m["chs"])
            self.pages, self.offset = layout(self.ram, self.chs)
            self.base = self.ram<<20
            self.lower = (self.base+self.offset)//PAGE
            self.first = (self.base+m["stored"])//PAGE
            if (m["stored"] != path.stat().st_size or m["stored"] % PAGE or
                    not self.lower <= self.first <= FD_BASE//PAGE or
                    m["size"] % 512 or not 0 < m["size"] <= math.prod(self.chs)*512):
                raise ValueError("压缩盘的几何参数或长度不符")
            digest = hashlib.sha256()
            while block := f.read(1<<20):
                digest.update(block)
            if digest.hexdigest() != m["payload"]:
                raise ValueError("压缩数据或页表校验失败")
            f.seek(PAGE)
            self.table = f.read(self.offset-PAGE)

    def config(self, cursor=None):
        cursor = self.first if cursor is None else cursor
        if not self.first <= cursor <= FD_BASE//PAGE:
            raise ValueError("可写页位置越界")
        return self.lower | self.first<<16 | cursor<<32 | (self.pages-1)<<48

    def unpack(self, dest=None):
        codec = Codec()
        digest = hashlib.sha256()
        with self.path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as disk:
            out = dest.open("xb") if dest else None
            try:
                for i in range((self.meta["size"]+PAGE-1)//PAGE):
                    word, = struct.unpack_from("<I", self.table, i*4)
                    data = ZERO
                    if word:
                        start = (word & 0xffffff)*16-self.base
                        stop = start+((word>>24) or 256)*16
                        if start < self.offset or stop > len(disk):
                            raise ValueError(f"第 {i} 页越界")
                        data = codec.expand(disk[start:stop])
                    raw = data[:self.meta["size"]-i*PAGE]
                    digest.update(raw)
                    if out and data != ZERO:
                        out.seek(i*PAGE)
                        out.write(raw)
                if digest.hexdigest() != self.meta["sha256"]:
                    raise ValueError("还原的 IDE 内容与打包前不同")
                if out:
                    out.truncate(self.meta["size"])
            except BaseException:
                if out:
                    dest.unlink()
                raise
            finally:
                if out:
                    out.close()

    def check_config(self, board, cursor):
        if info(board) & MASK != self.config(cursor):
            raise IOError("压缩盘配置和实际页表不一致")

    def changes(self, board, *, fetch=False, verify=False):
        # 先在客机里正常关机. 停掉 CPU 后寄存器会归零, 可以用页表重新找出已用的最后一页.
        def snapshot():
            control = board.register(0) & 65535
            status = info(board)
            if control and (not control & 32 or control >> 8 != self.ram):
                raise ValueError("当前客机没有启用这个内存大小的压缩盘")
            if (status >> 68) & 15 or board.register(3) & 30:
                raise IOError("硬盘还在读写, 请先在客机内关机")
            return control, status & MASK, board.register(15) >> 96

        before = snapshot()
        if board.read(self.base, PAGE) != self.header:
            raise ValueError("DDR 里的盘和指定的压缩盘不同")
        if verify:
            with self.path.open("rb") as f:
                f.seek(self.offset)
                while block := f.read(65536):
                    pos = self.base+f.tell()-len(block)
                    if board.read(pos, len(block)) != block:
                        raise IOError(f"DDR 原始数据在 {pos:08x} 处回读不一致")

        # 一张盘每个逻辑页最多有一个副本. 旧页表里的只读指针不得改指别的原始块.
        table = board.read(self.base+PAGE, len(self.table))
        mapping = {}
        for i, ((old,), (new,)) in enumerate(zip(struct.iter_unpack("<I", self.table),
                                                struct.iter_unpack("<I", table), strict=True)):
            if new == old:
                continue
            slot = new >> 8
            if i >= self.pages or new & 255 or not self.first <= slot < FD_BASE//PAGE or slot in mapping:
                raise ValueError(f"第 {i} 页的可写副本地址无效或重复")
            mapping[slot] = i
        cursor = self.first+len(mapping)
        if mapping and max(mapping) >= cursor:
            raise ValueError("写盘页号不连续")
        if before[0]:
            self.check_config(board, cursor)
        data = board.read(self.first*PAGE, len(mapping)*PAGE) if fetch else None
        if snapshot() != before:
            raise IOError("读取期间客机写过盘, 请关机后重试")
        return mapping, data

    def current_cursor(self, board, verify=False):
        mapping, _ = self.changes(board, verify=verify)
        return self.first+len(mapping)

    def save(self, board, dest):
        mapping, data = self.changes(board, fetch=True)
        self.unpack(dest)
        try:
            with dest.open("r+b") as out:
                for slot, i in mapping.items():
                    offset = (slot-self.first)*PAGE
                    page = data[offset:offset+PAGE]
                    # 末柱面原来可能是补零的. 客机真写到那里就保留下来, 文件仍按扇区对齐.
                    end = (len(page.rstrip(b"\0"))+511)//512*512
                    n = max(end, self.meta["size"]-i*PAGE)
                    if n:
                        out.seek(i*PAGE)
                        out.write(page[:n])
        except BaseException:
            dest.unlink()
            raise
        return len(mapping)

    def describe(self):
        m = self.meta
        print(f"原始 {m['size']} 字节, CHS {self.chs}, 置零的 FAT 空闲区 {m['free']} 字节")
        print(f"客机 {self.ram} MiB, 盘占 {m['stored']/2**20:.3f} MiB, "
              f"可改写 {FD_BASE//PAGE-self.first} 页, 每页 4 KiB")
        print(f"还原后的 SHA-256 {m['sha256']}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    ops = p.add_subparsers(dest="op", required=True)
    build = ops.add_parser("build")
    build.add_argument("source", type=Path)
    build.add_argument("volume", type=Path)
    build.add_argument("--ram", type=int, default=32)
    build.add_argument("--chs", type=int, nargs=3)
    build.add_argument("--fat32", action="store_true", help="把 FAT32 已释放的簇置零, 不改源盘")
    verify = ops.add_parser("verify")
    verify.add_argument("volume", type=Path)
    verify.add_argument("--output", type=Path, help="另存还原的原始盘, 不覆盖已有文件")
    a = p.parse_args()
    if a.op == "build":
        create(a.source, a.volume, a.ram, a.chs, a.fat32)
    volume = Volume(a.volume)
    volume.unpack(getattr(a, "output", None))
    volume.describe()
