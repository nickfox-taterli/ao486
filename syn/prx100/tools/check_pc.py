"""用专用软盘验收实板, 复位并覆盖板上的临时磁盘."""

import argparse
from pathlib import Path
import time

from board import Board
from capture import capture, check_bars
from inputs import keyboard
from pcctl import boot, status


def wait_for(board, text, timeout):
    deadline = time.monotonic() + timeout
    for expected in text:
        while time.monotonic() < deadline:
            value = board.register(7)
            if value & 0x100:
                got = chr(value & 255)
                print(f"E9 收到 {got!r}", flush=True)
                if got != expected:
                    raise IOError(f"预期 {expected!r}, 收到 {got!r}")
                break
            time.sleep(0.01)
        else:
            raise TimeoutError(f"等不到验收标志 {expected!r}")


def check(board, device, output):
    build = Path(__file__).resolve().parents[1] / "build"
    boot(board, floppy=build / "cache.img", verify=True)
    wait_for(board, "ABBB", 10)
    print("一级缓存自修改代码检查通过")
    boot(board, floppy=build / "check.img", verify=True)
    start = time.monotonic()
    wait_for(board, "BDPMV", 60)
    print(f"启动到 VGA 写完用时 {time.monotonic()-start:.2f} s")
    if board.read((32 << 20) + 512, 512) != bytes.fromhex("6a 48") * 256:
        raise IOError("IDE 写入和主机看到的扇区不一致")
    if not board.register(1) & (1 << 49):
        raise IOError("CPU 没进入保护模式")
    keyboard(board, [["a"]], 0)
    wait_for(board, "K", 3)
    # 在串口收完字节的位置注入 B 键和松开报文. 这一步不替代插上实体 USB 键盘测试.
    reports = bytes.fromhex("57 ab 01 00 00 05 00 00 00 00 00 57 ab 01") + bytes(8)
    board.register(10, 0)
    board.registers((10, 0x100 | data) for data in reports)
    wait_for(board, "U", 3)
    before = board.register(8)
    image = capture(device, output, 15)
    after = board.register(8)
    check_bars(image, left=160, width=960)
    if (after >> 32 & 0xffffffff) == (before >> 32 & 0xffffffff):
        raise IOError("VGA 帧计数停止")
    if (after >> 112, after >> 64 & 0xffffffff) != (before >> 112, before >> 64 & 0xffffffff):
        raise IOError("采集期间视频有溢出, 丢帧或缺行")
    print("软盘引导, IDE 读写, 保护模式, 扩展内存, VGA 13h, PS/2, HID 报文注入和 HDMI 验收通过")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="/dev/video0")
    parser.add_argument("--output", type=Path, default=Path("build/check.png"))
    parser.add_argument("--serial")
    parser.add_argument("--divisor", type=int, default=0)
    args = parser.parse_args()
    with Board(args.serial, args.divisor) as conn:
        try:
            check(conn, args.device, args.output)
        finally:
            status(conn)
