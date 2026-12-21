#!/usr/bin/env python3
"""关机后核对 Z7TEST 的结果. 既能读原始盘, 也能检查导出的两个文件."""
import argparse
from pathlib import Path
import re
import struct
import subprocess

FILES = ('Z7LOG.TXT', 'Z7DATA.BIN')


def partition(source, lba=None):
    if lba is None:
        with source.open('rb') as f:
            boot = f.read(512)
        if boot[510:] != b'\x55\xaa' or boot[450] not in (1, 4, 6, 11, 12, 14):
            raise ValueError('没有找到第一个 FAT 分区, 可以用 --lba 指定扇区号')
        lba = struct.unpack_from('<I', boot, 454)[0]
    if not 0 <= lba < source.stat().st_size // 512:
        raise ValueError('起始扇区越界')
    return lba


def readback(source, lba):
    if source.is_dir():
        return [source.joinpath(name).read_bytes() for name in FILES]
    lba = partition(source, lba)
    print(f'FAT 起点 LBA {lba}')
    return [subprocess.check_output(['mcopy', '-i', f'{source}@@{512*lba}', '::'+name, '-'])
            for name in FILES]


def verify(report, data):
    # 主机自己算每个字的值, 不依赖客机报告中的 PASS.
    for expected in (b'Windows 4.00', b'CPUID   GeniuneAO486', b'1 MiB memory pattern    PASS',
                     b'64 KiB file round trip     PASS', b'1024 PL-PS I/O tests   PASS', b'Result   PASS'):
        if expected not in report:
            raise ValueError(f'报告里缺少 {expected!r}')
    if not re.search(rb'ARM clock +[1-9][0-9]* ms', report):
        raise ValueError('ARM 计时不对')
    if len(data) != 65536:
        raise ValueError(f'应该有 65536 字节, 实际为 {len(data)}')
    for i, (word,) in enumerate(struct.iter_unpack('<I', data)):
        expected = (i * 0x9e3779b9 ^ i >> 1 ^ 0x7a37b1a5) & 0xffffffff
        if word != expected:
            raise ValueError(f'偏移 {4*i:#x} 应为 {expected:08x}, 读到 {word:08x}')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('--lba', type=int)
    p.add_argument('--export', type=Path, help='核对成功后把报告和数据保存在这个目录')
    a = p.parse_args()
    report, data = readback(a.source, a.lba)
    print(report.decode('ascii', errors='replace').strip())
    verify(report, data)
    if a.export:
        a.export.mkdir(exist_ok=True, parents=True)
        for name, raw in zip(FILES, [report, data]):
            a.export.joinpath(name).write_bytes(raw)
    print('Windows 95, CPUID, 1024 次端口往返和全部 16384 个 32 位字都通过')
