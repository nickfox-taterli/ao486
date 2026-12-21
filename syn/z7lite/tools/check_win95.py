#!/usr/bin/env python3
"""关机后核对 Z7TEST 的结果. 既能读原始盘, 也能检查导出的两个文件."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import time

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


def verify_report(report):
    lines = [line for line in report.splitlines() if line]
    checks = (rb"Windows 4\.00 +build [0-9]+", rb"CPUID +GeniuneAO486 +RAM +([1-9][0-9]*) KiB",
              rb"1 MiB memory pattern +PASS +\(([1-9][0-9]*) ms\)", rb"64 KiB file round trip +PASS",
              rb"ARM clock +([1-9][0-9]*) ms +1024 PL-PS I/O tests +PASS", rb"Result +PASS")
    if len(lines) != len(checks):
        raise ValueError("Z7TEST 报告行数不对")
    values = []
    for line, rule in zip(lines, checks):
        found = re.fullmatch(rule, line)
        if not found:
            raise ValueError(f"Z7TEST 自检未通过或格式不对, {line!r}")
        values.extend(map(int, found.groups()))
    ram, guest_ms, arm_ms = values
    # Windows 取整到系统滴答. 两个时钟要大致对得上, 不要求同一毫秒.
    if abs(guest_ms-arm_ms) > max(150, arm_ms/10):
        raise ValueError("ARM 和 Win95 的计时偏差过大")
    return ram


def verify(report, data):
    # 主机自己算每个字的值, 不依赖客机报告中的 PASS.
    verify_report(report)
    if len(data) != 65536:
        raise ValueError(f'应该有 65536 字节, 实际为 {len(data)}')
    for i, (word,) in enumerate(struct.iter_unpack('<I', data)):
        expected = (i * 0x9e3779b9 ^ i >> 1 ^ 0x7a37b1a5) & 0xffffffff
        if word != expected:
            raise ValueError(f'偏移 {4*i:#x} 应为 {expected:08x}, 读到 {word:08x}')


def debug_report(data):
    # ARM 每三秒往同一个日志里打一次状态, 有时会插到调试口两个字节之间.
    data = re.sub(rb't=[\d.]+ rate=\d+/s fd=\d+\+\d+ hd=\d+\+\d+ ticks=\d+ '
                  rb'cs:ip=[0-9a-f:]+ mode=[0-9a-f]+ eax=[0-9a-f]+ esp=[0-9a-f]+ status=[0-9a-f]+\n',
                  b'', data)
    if b'Z7TEST FAIL' in data:
        raise ValueError('Win95 自检失败')
    _, start, rest = data.partition(b'Z7TEST BEGIN\r\n')
    report, end, _ = rest.partition(b'Z7TEST PASS\r\n')
    if start and end:
        verify_report(report)
        return report


def check_status(report, status):
    ram = verify_report(report)
    if not status['run'] or status['exchanges'] != 1024 or not status['ide_write']:
        raise ValueError('PS 记录的客机状态, 端口次数或磁盘写入不对')
    if not 0 <= status['ram']*1024-ram < 1024:
        raise ValueError('Windows 上报的内存和启动配置不符')


def live(folder, board):
    from ctl import Console
    folder.mkdir(parents=True, exist_ok=True)
    with closing(Console(board)) as console:
        deadline = time.monotonic()+360
        log = bytearray()
        while time.monotonic() < deadline:
            log.extend(console.debug_since(len(log)))
            report = debug_report(bytes(log))
            if report:
                time.sleep(3)
                status = console.status()
                check_status(report, status)
                (folder/'debug.log').write_bytes(log)
                (folder/'Z7HOST.TXT').write_bytes(report)
                (folder/'status.json').write_text(json.dumps(status, indent=2)+'\n')
                console.frame().save(folder/'win95.png')
                print(report.decode('ascii').strip())
                print('端口计数和内存配置通过, 正常关机后可以取回硬盘复核')
                return
            time.sleep(.25)
    raise TimeoutError('没收到现场报告, 请确认使用新版 Z7TEST 并检查启动组')


def compare(folder, report):
    if (folder/'Z7HOST.TXT').is_file():
        if (folder/'Z7HOST.TXT').read_bytes() != report:
            raise ValueError('调试口和磁盘上的报告有差异')
        if debug_report((folder/'debug.log').read_bytes()) != report:
            raise ValueError('ARM 日志和磁盘上的报告有差异')
        status = json.loads((folder/'status.json').read_bytes())
        check_status(report, status)
        print('调试口, ARM 快照和盘上的报告一致')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path, nargs='?')
    p.add_argument('--board', default=os.getenv('Z7_BOARD'))
    p.add_argument('--live', type=Path, help='从独立启动的自检盘读取调试口报告, 保存快照和 VGA')
    p.add_argument('--lba', type=int)
    p.add_argument('--export', type=Path, help='核对成功后把报告和数据保存在这个目录')
    a = p.parse_args()
    if a.live:
        if a.source or not a.board or a.export or a.lba is not None:
            p.error('现场验收只需要 --live 和 --board, 也可设 Z7_BOARD')
        live(a.live,a.board)
        raise SystemExit
    if not a.source:
        p.error('请指定硬盘或保存测试记录的目录')
    report, data = readback(a.source, a.lba)
    print(report.decode('ascii', errors='replace').strip())
    verify(report, data)
    if a.source.is_dir():
        compare(a.source, report)
    if a.export:
        a.export.mkdir(exist_ok=True, parents=True)
        compare(a.export, report)
        for name, raw in zip(FILES, [report, data]):
            a.export.joinpath(name).write_bytes(raw)
    print('Windows 95, CPUID, 1024 次端口往返和全部 16384 个 32 位字都通过')
