"""从仓库里的原盘提取两个系统文件, 生成上电直进 FreeDOS 的 9 位 ROM."""

import argparse
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
import struct

from firmware import BIOS, VGABIOS, FLOPPY, FD_BASE, EMPTY_CHS, scratch_disk, setup

FILL, ADDRESS, REGISTER, END = 0x1fc, 0x1fd, 0x1fe, 0x1ff
BANKS = 35


def minimal_disk():
    src = FLOPPY.read_bytes()
    if struct.unpack_from("<HBHBHH", src, 11) != (512, 1, 1, 2, 224, 2880):
        raise ValueError("需要 1.44 MiB FAT12 软盘")
    disk = bytearray(len(src))
    disk[:512] = src[:512]
    disk[43:54] = b"NO NAME    "
    disk[512:515] = src[512:515]
    first = 2
    root = 19 * 512
    for name in (b"KERNEL  SYS", b"COMMAND COM", b"AUTOEXECBAT"):
        if name == b"AUTOEXECBAT":
            data = b"@echo off\r\nver\r\nprompt $p$g\r\n"
            entry = name + entry[11:]
        else:
            entry = next(src[p:p+32] for p in range(19*512, 33*512, 32) if src[p:p+11] == name)
            cluster, size = struct.unpack_from("<HI", entry, 26)
            data = bytearray()
            while 2 <= cluster < 2849 and len(data) < size:
                start = (31 + cluster) * 512
                data += src[start:start+512]
                pair = struct.unpack_from("<H", src, 512 + cluster * 3 // 2)[0]
                cluster = (pair >> (4 if cluster & 1 else 0)) & 0xfff
            if len(data) < size:
                raise ValueError(f"{name} 簇链不完整")
            data = data[:size]
        disk[root:root+32] = entry
        struct.pack_into("<HI", disk, root + 26, first, len(data))
        root += 32
        start = (31 + first) * 512
        disk[start:start+len(data)] = data
        last = first + (len(data) - 1) // 512
        for cluster in range(first, last+1):
            p = 512 + cluster * 3 // 2
            value = (0xfff if cluster == last else cluster + 1) << (4 if cluster & 1 else 0)
            disk[p] |= value & 255
            disk[p+1] |= value >> 8
        first = last + 1
    disk[10*512:19*512] = disk[512:10*512]
    return bytes(disk)


def words(number, count):
    if not 0 <= number < 1 << (count * 9):
        raise ValueError("ROM 参数越界")
    return [number >> (9 * i) & 511 for i in reversed(range(count))]


def compress(data):
    # 低 256 个码字就是原字节. 重复串用一个长度加两字的距离, 直接从 DDR 往回找.
    recent = defaultdict(lambda: deque(maxlen=16))
    pos = 0
    while pos < len(data):
        key = data[pos:pos+4]
        length = 1
        if len(key) == 4:
            for old in reversed(recent[key]):
                if pos - old >= 1 << 18:
                    break
                n = 4
                while n < min(255, len(data) - pos) and data[old+n] == data[pos+n]:
                    n += 1
                if n > length:
                    length, distance = n, pos - old
        if key == bytes(4):
            n = 4
            while n < min(0x3ffff, len(data) - pos) and data[pos+n] == 0:
                n += 1
            if n >= length:
                length, distance = n, 0
        if length == 1:
            yield data[pos]
        elif not distance:
            yield FILL
            yield from words(length, 2)
        else:
            yield 0x100 + length - 4
            yield from words(distance, 2)
        if length <= 255:
            for j in range(pos, pos+length):
                recent[data[j:j+4]].append(j)
        pos += length


def program(hz, disk):
    def reg(addr, value):
        return [REGISTER] + words((addr << 32) | value, 5)

    cyl, heads, spt = EMPTY_CHS
    yield from reg(5, (32 << 16) + cyl * heads * spt * 32)
    images = [(0xf0000, BIOS.read_bytes()), (0xc0000, VGABIOS.read_bytes()), (FD_BASE, disk)]
    images += [((32 << 20) + sector * 512, data) for sector, data in scratch_disk()]
    for addr, data in images:
        yield ADDRESS
        yield from words(addr >> 4, 3)
        yield from compress(data)
    for addr, value in setup(hz, now=datetime(2026, 1, 1, 12)):
        yield from reg(addr, value)
    yield END


def generate(folder, divisor):
    disk = minimal_disk()
    tokens = list(program(1000000000 // divisor, disk))
    count = BANKS * 4096
    print(f"自启动 ROM 使用 {len(tokens)} / {count} 个 9 位字")
    if len(tokens) > count:
        raise ValueError("启动镜像太大")
    tokens += [END] * (count - len(tokens))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dos.img").write_bytes(disk)
    for bank in range(BANKS):
        part = tokens[bank*4096:(bank+1)*4096]
        (folder / f"boot{bank:02}.hex").write_text("".join(f"{x:03x}\n" for x in part))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--divisor", type=int, default=32)
    args = parser.parse_args()
    generate(args.folder, args.divisor)
