"""PRXTEST.EXE 运行时可以先读现场报告. 关机并结束供盘后再次核对硬盘结果."""

import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import time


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


def debug_report(console):
    if b"PRXTEST FAIL" in console:
        raise ValueError("Win95 自检报告失败")
    _, begin, text = console.partition(b"PRXTEST BEGIN\r\n")
    report, end, _ = text.partition(b"PRXTEST PASS\r\n")
    if begin and end:
        verify_report(report)
        return report


def live(folder, device, serial=None):
    import ide_host
    import pcctl
    import packed
    folder.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    console = bytearray()
    source = pcctl.Board(serial, 0) if serial else ide_host.Client(ide_host.SOCKET)
    with source as board:
        control = board.register(0)
        local = control & 32
        while time.monotonic()-start < 240:
            if local:
                packed.info(board)
            data, overflow = pcctl.read_console(board)
            if overflow:
                raise RuntimeError("串口溢出, 请重新启动验收")
            console.extend(data)
            report = debug_report(console)
            if report:
                (folder/"PRXHOST.TXT").write_bytes(report)
                print(report.decode("ascii").strip())
                if device:
                    from capture import capture_pc
                    # 先等消息框画完, 再检查采集卡和 VGA 帧计数.
                    time.sleep(2)
                    capture_pc(board, device, folder/"win95.png")
                pcctl.status(board)
                if local:
                    counts = packed.counters(board)
                    if counts["fault"] or not all(counts[k] for k in ("writes", "reads", "inflates", "used")):
                        raise RuntimeError(f"压缩盘缺少读写记录, {counts}")
                    data = dict(counts, control=control & 65535, hz=control >> 32, ram=control >> 8 & 255)
                    (folder/"packed.json").write_text(json.dumps(data, indent=2)+"\n")
                return
            time.sleep(.25)
    raise TimeoutError("没有收到完整报告, 检查启动组并使用新版 PRXTEST.EXE")


def compare(folder, report):
    if (folder/"PRXHOST.TXT").read_bytes() != report:
        raise ValueError("现场报告和磁盘版本不同")
    print("调试端口和硬盘上的两份报告逐字节一致")


def check(image, lba=None, out=None):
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
    data = read("PRXDATA.BIN")
    verify(report, data)
    if out:
        compare(out, report)
        (out/"PRXLOG.TXT").write_bytes(report)
        (out/"PRXDATA.BIN").write_bytes(data)
    print(f"FAT 分区起点 LBA {lba}, 版本, CPUID 和全部 16384 个 32 位字均通过")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, nargs="?", help="原始硬盘镜像或已提取结果的目录")
    parser.add_argument("--live", type=Path, help="读现场报告, 写入这个目录")
    parser.add_argument("--serial", help="直接使用指定的下载器, 默认从供盘进程读取")
    parser.add_argument("--device", help="读现场报告后再保存 HDMI 采集图")
    parser.add_argument("--out", type=Path, help="核对同一轮的现场报告并提取两个自检文件")
    parser.add_argument("--lba", type=int)
    args = parser.parse_args()
    if bool(args.live) == bool(args.image) or (args.device and not args.live):
        parser.error("用 --live 记录现场或给出镜像, 只有记录现场时需要 --device")
    if args.serial and not args.live:
        parser.error("--serial 只能用于 --live")
    if (args.live or args.image.is_dir()) and (args.lba is not None or args.out):
        parser.error("--lba 和 --out 只在读取硬盘时使用")
    if args.live:
        live(args.live, args.device, args.serial)
    elif args.image.is_dir():
        report = (args.image / "PRXLOG.TXT").read_bytes()
        print(report.decode("ascii", errors="replace").strip())
        verify(report, (args.image / "PRXDATA.BIN").read_bytes())
        if (args.image/"PRXHOST.TXT").exists():
            compare(args.image, report)
        print("已提取的报告和 65536 字节测试数据全部通过")
    else:
        check(args.image, args.lba, args.out)
