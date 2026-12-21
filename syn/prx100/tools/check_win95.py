"""Windows 95 关机并结束供盘后, 从主机核对 PRXTEST.EXE 留下的结果."""

import argparse
from pathlib import Path
import re
import struct
import subprocess


def verify_report(report):
    lines = [line for line in report.splitlines() if line]
    checks = (rb"Windows 4\.00 +build [0-9]+", rb"CPUID +GeniuneAO486 +RAM +[1-9][0-9]* KiB",
              rb"1 MiB memory pattern +PASS +\([1-9][0-9]* ms\)",
              rb"64 KiB file round trip +PASS", rb"Result +PASS")
    if len(lines) != len(checks):
        raise ValueError("Windows 自检报告格式不对")
    for rule,line in zip(checks,lines):
        if not re.fullmatch(rule,line):
            raise ValueError(f"Windows 自检未通过或格式不对, {line!r}")


def verify(report, data):
    verify_report(report)
    if len(data) != 65536:
        raise ValueError(f"PRXDATA.BIN 应为 65536 字节, 实际为 {len(data)}")
    for index, (word,) in enumerate(struct.iter_unpack("<I", data)):
        expected = (index * 0x9e3779b9 ^ index >> 1 ^ 0x486a555a) & 0xffffffff
        if word != expected:
            raise ValueError(f"偏移 {4*index:#x} 应为 {expected:08x}, 实际为 {word:08x}")


def check(image, lba=None):
    if lba is None:
        with image.open("rb") as file:
            mbr = file.read(512)
        if mbr[510:] != b"\x55\xaa" or mbr[450] not in (4, 6, 11, 12, 14):
            raise ValueError("第一个分区不是 FAT16/32, 请用 --lba 指定盘符对应的起始扇区")
        lba = struct.unpack_from("<I", mbr, 454)[0]
    if not 0 <= lba < image.stat().st_size // 512:
        raise ValueError("起始扇区越界")

    def read(name):
        # mcopy 用二进制读, 保留文件里的零和回车.
        return subprocess.check_output(["mcopy", "-i", f"{image}@@{lba*512}", "::" + name, "-"])

    report = read("PRXLOG.TXT")
    print(report.decode("ascii", errors="replace").strip())
    verify(report, read("PRXDATA.BIN"))
    print(f"FAT 分区起点 LBA {lba}, 版本, CPUID 和全部 16384 个 32 位字均通过")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="原始硬盘镜像或已提取 PRXLOG.TXT 和 PRXDATA.BIN 的目录")
    parser.add_argument("--lba", type=int)
    args = parser.parse_args()
    if args.image.is_dir():
        if args.lba is not None:
            parser.error("目录不需要 --lba")
        report = (args.image / "PRXLOG.TXT").read_bytes()
        print(report.decode("ascii", errors="replace").strip())
        verify(report, (args.image / "PRXDATA.BIN").read_bytes())
        print("已提取的报告和 65536 字节测试数据全部通过")
    else:
        check(args.image, args.lba)
