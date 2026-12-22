"""替代旧 Nios II 的开机配置, 仿真和实板共用寄存器序列."""

from datetime import datetime
from pathlib import Path
import struct
import math

ROOT = Path(__file__).resolve().parents[3]
BIOS = ROOT / "sd/bios/bochs_legacy"
VGABIOS = ROOT / "sd/vgabios/vgabios-lgpl"
FLOPPY = ROOT / "sd/fd_1_44m/fdboot.img"
FD_BASE = 0x0f600000
MAILBOX = 0x0f7e0000
EMPTY_CHS = (16, 16, 63)


def geometry(path, chs=None):
    if path is None:
        return EMPTY_CHS
    size = path.stat().st_size
    if size == 0 or size % 512:
        raise ValueError("原始硬盘镜像须按 512 字节对齐")
    # 最后一个柱面允许补零. 老系统的 CHS 要和分区时一致, 可以显式给出.
    if chs is None:
        chs = ((size + 516095) // 516096, 16, 63)
    if math.prod(chs) * 512 < size:
        raise ValueError("指定的 CHS 装不下整张硬盘镜像")
    return chs


def scratch_disk():
    """空白临时硬盘上建一个 FAT16 分区, 只返回清零后还需要填的扇区."""
    cylinders, heads, spt = EMPTY_CHS
    sectors = (cylinders * heads - 1) * spt
    mbr = bytearray(512)
    mbr[:2] = bytes.fromhex("cd 18")
    struct.pack_into("<8BII", mbr, 446, 0, 1, 1, 0, 4, heads-1, spt, cylinders-1, spt, sectors)
    mbr[510:] = bytes.fromhex("55 aa")
    yield 0, bytes(mbr)

    # 一簇两个扇区. 两份 FAT 各 32 个扇区, 根目录留 512 项.
    boot = bytearray(512)
    boot[:11] = bytes.fromhex("eb 3c 90") + b"MSDOS5.0"
    struct.pack_into("<HBHBHHBHHHII", boot, 11, 512, 2, 1, 2, 512, sectors, 0xf8,
                     32, spt, heads, spt, 0)
    struct.pack_into("<BBBI11s8s", boot, 36, 0x80, 0, 0x29, 0x486100, b"NO NAME    ", b"FAT16   ")
    boot[62:64] = mbr[:2]
    boot[510:] = mbr[510:]
    yield spt, bytes(boot)
    for offset in (1, 33):
        yield spt + offset, bytes.fromhex("f8 ff ff ff") + bytes(508)


def identify(chs):
    cylinders, heads, spt = chs
    total = cylinders * heads * spt
    words = [0] * 256
    words[:7] = [0x40, min(cylinders, 16383), 0, heads, 512 * spt, 512, spt]
    for start, length, text in [(10, 10, "PRX100-1"), (23, 4, "1.0"), (27, 20, "ao486 IDE")]:
        words[start:start+length] = struct.unpack(f">{length}H", text.encode().ljust(2*length))
    words[20:23] = [3, 512, 4]
    words[47:54] = [16, 1, 1 << 9, 0, 0x200, 0x200, 7]
    words[54:57] = [min(cylinders, 16383), heads, spt]
    for offset in (57, 60, 100):
        words[offset:offset+2] = [total & 0xffff, total >> 16]
    words[65:69] = [120] * 4
    words[80] = 0x7e
    words[82:88] = [0x4000, 0x7400, 0x4000] * 2
    words[93] = 0x6001
    return [words[i] | (words[i+1] << 16) for i in range(0, 256, 2)]


def cmos(chs, ram_mib, floppy, now):
    def bcd(n):
        return n // 10 * 16 + n % 10

    cyl, heads, spt = chs
    table = bytearray(128)
    table[0:6:2] = bytes(map(bcd, [now.second, now.minute, now.hour]))
    table[6:10] = bytes(map(bcd, [now.isoweekday() % 7 + 1, now.day, now.month, now.year % 100]))
    table[0x0a:0x0e] = bytes([0x26, 2, 0, 0x80])
    table[0x10] = 0x40 if floppy else 0
    table[0x12] = 0xf0
    table[0x14] = 0x0c | int(floppy)
    struct.pack_into("<H", table, 0x15, 640)
    for offset in (0x17, 0x30):
        struct.pack_into("<H", table, offset, min(0xfc00, (ram_mib - 1) * 1024))
    table[0x19] = 47
    struct.pack_into("<HBHBHB", table, 0x1b, min(cyl, 65535), heads, 0xffff,
                     0xc8 if heads > 8 else 0xc0, min(cyl, 65535), spt)
    table[0x2d] = 0x20 if floppy else 0
    struct.pack_into(">H", table, 0x2e, sum(table[0x10:0x2e]))
    table[0x32] = table[0x37] = bcd(now.year // 100)
    struct.pack_into("<H", table, 0x34, (ram_mib - 16) * 16)
    table[0x39] = 0 if cyl <= 1024 else 1 if cyl * heads <= 131072 else 2
    return table


def setup(hz, ram_mib=32, chs=EMPTY_CHS, floppy=True, remote=False, now=None, ethernet=False, packed=None):
    if not 16 <= ram_mib <= 224:
        raise ValueError("内存大小须在 16 到 224 MiB 之间")
    cyl, heads, spt = chs
    if not (1 <= cyl <= 65535 and 1 <= heads <= 16 and 1 <= spt <= 63):
        raise ValueError("CHS 超出控制器范围")
    if packed is not None and (remote or not 0 < packed < 1 << 68 or cyl*heads*spt > 1 << 23):
        raise ValueError("压缩盘不能和主机供盘同时启用, 容量上限 4 GiB")
    if not remote and packed is None and (ram_mib << 20) + cyl * heads * spt * 512 > FD_BASE:
        raise ValueError("硬盘超出 DDR 剩余空间, 可用主机模式")
    control = (ram_mib << 8) | (int(ethernet) << 4) | (int(remote) << 2) | 1
    if packed is not None:
        control |= 32
    yield 0, 0
    yield 0, control
    # 先解除复位, 等压缩盘记下页表位置之后再放行 CPU.
    if packed is not None:
        yield 14, packed
    # 软驱接口的等待寄存器只有 16 位. 虚拟介质没有机械寻道时间.
    params = [int(floppy), 0, 80, 18, 2880, 2, FD_BASE >> 9, hz // 10000,
              hz // 1000, hz // 600, hz // 500, hz // 2000, 0x80 if floppy else 0x20]
    for i, val in enumerate(params):
        yield 0x200 + i, min(val, 65535) if 7 <= i <= 11 else val
    for value in identify(chs):
        yield 0x300, value
    params = [cyl, heads, spt, heads*spt, cyl*heads*spt, 0 if remote or packed is not None else ram_mib << 11]
    for i, val in enumerate(params, 1):
        yield 0x300 + i, val
    yield 0x180, hz - 1
    yield 0x181, round(hz / 8192)
    for i, val in enumerate(cmos(chs, ram_mib, floppy, now or datetime.now())):
        yield 0x100 + i, val
    yield 0, control | 2


if __name__ == "__main__":
    import sys
    hz = int(sys.argv[1]) if len(sys.argv) > 1 else 1000000000 // 22
    for address, data in setup(hz, now=datetime(2026, 1, 1, 12)):
        print(f"{address:x} {data:x}")
