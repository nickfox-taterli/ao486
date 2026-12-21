"""用解压器的总线记录逐笔比对原文件和实板初始化命令."""

from datetime import datetime
from pathlib import Path
import struct
import sys

from autoboot import minimal_disk
from firmware import BIOS, VGABIOS, FD_BASE, setup, scratch_disk


def expected(divisor):
    yield 0x4000005, 40832 * 64
    images = [(0xf0000, BIOS.read_bytes()), (0xc0000, VGABIOS.read_bytes()), (FD_BASE, minimal_disk())]
    images += [((32 << 20) + n*512, data) for n, data in scratch_disk()]
    for addr, data in images:
        for i in range(0, len(data), 16):
            yield 0x2000000 | ((addr+i) >> 4), int.from_bytes(data[i:i+16], "little")
    for addr, val in setup(1000000000 // divisor, now=datetime(2026, 1, 1, 12)):
        yield 0x4000000 | addr, val


record = Path(sys.argv[2] if len(sys.argv)>2 else "build/autoboot.bin")
actual = struct.iter_unpack("<I16s", record.read_bytes())
for n, ((addr, data), ref) in enumerate(zip(actual, expected(int(sys.argv[1])), strict=True)):
    if (addr, int.from_bytes(data, "little")) != ref:
        raise ValueError(f"第 {n+1} 笔不符, 实际 {addr:08x} {data.hex()}, 预期 {ref}")
print(f"自启动 {n+1} 笔总线事务全部吻合")
