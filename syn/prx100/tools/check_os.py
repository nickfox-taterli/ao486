"""用板上的 CPU 和真实 PC 端口验收 FreeDOS 或自编译的 Linux. 会重置客户机和临时盘."""

import argparse
from pathlib import Path
import struct
import time

from board import Board
import bzboot
from capture import capture_pc
from inputs import keyboard, mouse, text_keys
from pcctl import boot, read_console, status


BUILD = Path(__file__).resolve().parents[1] / "build"


def type_line(board, command):
    keyboard(board, text_keys(command + "\n"), 0.045)


def file_matches(board, ram, name, expected):
    # 空盘上只建一个小文件. DOS 和 Linux 分配的起始簇可以不同, 跟着根目录找.
    def sector(number):
        return board.read((ram << 20) + number * 512, 512)

    root = sector(63 + 1 + 2*32)
    for offset in range(0, 512, 32):
        if root[offset:offset+11] != name:
            continue
        cluster, size = struct.unpack_from("<HI", root, offset + 26)
        if not 2 <= cluster < 256 or size != len(expected):
            return False
        for fat in (64, 96):
            if struct.unpack_from("<H", sector(fat), 2*cluster)[0] < 0xfff8:
                return False
        return sector(160 + 2*(cluster-2))[:size] == expected
    return False


def until(test, timeout, message):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if test():
            return
        time.sleep(0.1)
    raise TimeoutError(message)


def check_dos(board):
    boot(board, floppy=BUILD / "dos.img", verify=True)
    # 等软盘把 COMMAND.COM 装完再敲键, 写完后从 DDR 独立核对 FAT16 文件.
    until(lambda: (board.register(3) >> 64 & 0xffffffff) >= 258, 30, "FreeDOS 没读完系统文件")
    time.sleep(1)
    type_line(board, "ver")
    type_line(board, r"echo ao486-prx100>c:\prx100.txt")
    until(lambda: file_matches(board, 32, b"PRX100  TXT", b"ao486-prx100\r\n"), 8, "临时盘内容不符")
    type_line(board, r"type c:\prx100.txt")
    print("FreeDOS 命令行和 IDE 写盘通过")


def check_linux(board, out, ram, device, big_file=False):
    kernel, initrd = BUILD / "linux/bzImage", BUILD / "linux/initramfs.cpio.gz"
    if not kernel.is_file() or not initrd.is_file():
        raise FileNotFoundError("请先运行 make linux")
    payloads = list(bzboot.parts(kernel, initrd, bzboot.CMDLINE, ram))
    boot(board, ram=ram, floppy=bzboot.LOADER, payloads=payloads, verify=True)
    begin = time.monotonic()
    log = bytearray()

    def received(flag):
        data, full = read_console(board)
        log.extend(data)
        if data:
            (out / "linux.log").write_bytes(log)
        if full or b"Kernel panic" in log or b"Oops:" in log:
            raise IOError("启动异常或串口溢出, 请查 linux.log")
        return flag in log

    until(lambda: received(b"load average:"), 120, "等不到 Linux 启动报告")
    if b"Linux prx100" not in log or b"AO486" not in log:
        raise IOError("内核或处理器标识不符")
    print(f"CPU 启动到用户态报告用时 {time.monotonic()-begin:.2f} s", flush=True)
    time.sleep(1)
    capture_pc(board, device, out / "linux-boot.png")
    # 走键盘输入和串口输出两条通道. 只在命令全部成功后才打印对应标记.
    type_line(board, "mount -t vfat /dev/sda1 /mnt && echo ao486-ide >/mnt/test.txt")
    type_line(board, "umount /mnt && echo flushed >/dev/ttyS0")
    until(lambda: received(b"flushed"), 12, "卸载临时盘失败")
    if not file_matches(board, ram, b"TEST    TXT", b"ao486-ide\n"):
        raise IOError("从 DDR 读取的 IDE 文件和写入内容不符")
    type_line(board, "mount -t vfat /dev/sda1 /mnt && cat /mnt/test.txt >/dev/ttyS0")
    until(lambda: received(b"ao486-ide"), 12, "重挂 IDE 读回失败")
    type_line(board, "cat /mnt/test.txt && umount /mnt")
    type_line(board, """awk 'BEGIN {print 3.25*4}' >/dev/ttyS0""")
    until(lambda: received(b"\n13\r\n") or b"\n13\n" in log, 10, "浮点模拟结果不符")
    # 老版 nanosleep 缺失时, BusyBox 也可能返回成功. 主机独立量一下两条消息间隔.
    type_line(board, "{ echo timer-start; sleep 3; echo timer-end; } >/dev/ttyS0")
    until(lambda: received(b"timer-start"), 10, "没有收到计时起点")
    start = time.monotonic()
    until(lambda: received(b"timer-end"), 10, "没有收到计时终点")
    elapsed = time.monotonic()-start
    if not 2.6 <= elapsed <= 5:
        raise IOError(f"sleep 3 实际耗时 {elapsed:.2f} s")
    print(f"Linux sleep 3 的串口标记相隔 {elapsed:.2f} s")
    type_line(board, "dd if=/dev/input/event1 of=/tmp/e bs=16 count=4")
    time.sleep(1)
    mouse(board, -17, 9, 1, True)
    time.sleep(0.5)
    type_line(board, "od -x /tmp/e; od -x /tmp/e >/dev/ttyS0; echo mouse-end >/dev/ttyS0")
    until(lambda: received(b"mouse-end"), 10, "收不到鼠标事件")
    events = (b"0001 0110 0001 0000", b"0002 0000 ffef ffff", b"0002 0001 0009 0000")
    if not all(pattern in log.lower() for pattern in events):
        raise IOError("鼠标按键或位移不符")
    print("Linux 用户态, IDE 卸载再挂载, 浮点模拟和 PS/2 键鼠通过")
    if big_file:
        # 和主机上 head -c 8388608 /dev/zero | cksum 的结果对照.
        start = time.monotonic()
        type_line(board, "dd if=/dev/zero of=/tmp/ram bs=4096 count=2048")
        type_line(board, "free; cksum /tmp/ram >/dev/ttyS0")
        until(lambda: received(b"2532515601 8388608 /tmp/ram"), 150, "8 MiB 文件校验失败")
        print(f"tmpfs 写入并校验 8 MiB 文件通过, 含键盘输入用时 {time.monotonic()-start:.2f} s")
        type_line(board, "ls -l /tmp/ram && rm /tmp/ram")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", choices=("dos", "linux"))
    parser.add_argument("--ram", type=int, default=64, help="Linux 内存, 单位 MiB")
    parser.add_argument("--big-file", action="store_true", help="在 Linux 的 tmpfs 中多写并校验 8 MiB")
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--serial")
    parser.add_argument("--divisor", type=int, default=0)
    parser.add_argument("--out", type=Path, default=BUILD)
    args = parser.parse_args()
    if args.big_file and args.system != "linux":
        parser.error("--big-file 只用于 Linux")
    args.out.mkdir(parents=True, exist_ok=True)
    with Board(args.serial, args.divisor) as conn:
        try:
            if args.system == "dos":
                check_dos(conn)
            else:
                check_linux(conn, args.out, args.ram, args.device, args.big_file)
            time.sleep(0.5)
            capture_pc(conn, args.device, args.out / (args.system + ".png"))
        finally:
            status(conn)
