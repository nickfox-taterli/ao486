"""通过下载器启动 PRX100 上的 ao486, 查看 CPU, 磁盘和视频状态."""

import argparse
import math
from pathlib import Path
import sys
import time

import bzboot
import ide_host
import packed
import net_load
import wire
from board import Board
from inputs import keyboard, mouse, text_keys
from firmware import BIOS, VGABIOS, FLOPPY, FD_BASE, geometry, scratch_disk, setup


def status(board):
    regs = board.batch([board.packet(3, i) for i in (0, 1, 2, 3, 4, 6, 8, 9, 10)])
    control, cpu, io, disk, counts, ps2, video, cache, usb = (int.from_bytes(v, "little") for v in regs)
    flags = board.status()
    print(f"板卡 {flags:02x}  CPU {control >> 32} Hz  控制 {control & 0xffff:04x}  "
          f"内存 {(control >> 8) & 255} MiB  键鼠 {ps2:x}")
    print(f"CS:EIP {cpu >> 32 & 0xffff:04x}:{cpu & 0xffffffff:08x}  "
          f"EAX {cpu >> 64 & 0xffffffff:08x}  ESP {cpu >> 96:08x}  "
          f"状态 {cpu >> 48 & 0xffff:04x}  POST {io >> 120:02x}  "
          f"中断 {io >> 112 & 255:02x}  IRQ {io >> 96 & 0xffff:04x}")
    print(f"周期 {counts & 0xffffffff}  访存 {counts >> 32 & 0xffffffff}  "
          f"I/O {counts >> 64 & 0xffffffff}  显存 {counts >> 96}  "
          f"末地址 {io & 0xffffffff:08x}  末端口 {io >> 32 & 0xffffffff:08x}")
    if cache:
        hits = cache & 0xffffffff
        misses = (cache >> 32) & 0xffffffff
        ratio = hits / max(hits + misses, 1)
        print(f"DDR 前端缓存 命中 {hits} 未命中 {misses} 读命中率 {ratio:.1%}  "
              f"写 {cache >> 64 & 0xffffffff} 外部写 {cache >> 96}")
    print(f"磁盘 读 {disk >> 64 & 0xffffffff} 写 {disk >> 96} 扇区  "
          f"LBA {disk >> 32 & 0xffffffff}  状态 {disk & 0xffff:04x}")
    if control & 32:
        stats = packed.counters(board)
        print("压缩盘 页 {pages} 查表 {maps} 解压 {inflates} 读 {reads} 写 {writes} 行  "
              "可写页 已用 {used} 剩余 {free}  状态 {state} 错误 {fault}".format(**stats))
    print(f"CH9350L 字节 {usb & 0xffffffff} 键盘 {usb >> 32 & 0xffff} 鼠标 {usb >> 48 & 0xffff} "
          f"异常 {usb >> 64 & 0xffff} 状态包 {usb >> 80 & 0xffff} 末四字节 {usb >> 96:08x}")
    if control & 16:
        nic = wire.info(board)
        link = f"{nic['mbps']} Mb/s" if nic['link'] else "未连接"
        print(f"NE2000 {nic['mac']}  {link}  收 {nic['rx']} 发 {nic['tx']}  "
              f"IRQ10 {nic['irq_count']}  坏帧 {nic['bad']}  溢出 {nic['overrun']}  丢包 {nic['missed']}")
    print(f"VGA {video & 0xffff}x{video >> 16 & 0xffff}  "
          f"帧 {video >> 32 & 0xffffffff}  丢帧 {video >> 64 & 0xffff}  "
          f"溢出 {video >> 80 & 0xffff}  HDMI 帧 {video >> 96 & 0xffff}  "
          f"缺行 {video >> 112}", flush=True)


def upload(board, path, address, verify, cleared=False, offset=0):
    sent = 0
    start = time.monotonic()
    with path.open("rb") as file:
        file.seek(offset)
        address += offset
        while block := file.read(65536):
            if not cleared or block.count(0) < len(block):
                board.write(address, block)
                sent += len(block)
            if verify and board.read(address, len(block)) != block:
                raise IOError(f"{path.name} 在 {address:08x} 处回读不一致")
            address += len(block)
    print(f"{path.name} 已传 {sent / 1024:g} KiB, {time.monotonic()-start:.2f} s", flush=True)


def boot(board, ram=32, floppy=FLOPPY, hdd=None, chs=None, remote=False, verify=False,
         payloads=(), ethernet=False, volume=None, reuse=False, upload_nic=None):
    if not board.status() & 1:
        raise RuntimeError("DDR 还没校准")
    hz = board.register(0) >> 32
    if not 10000000 <= hz <= 100000000:
        raise RuntimeError("请先下载整机位流")
    if upload_nic:
        if reuse or volume is None:
            raise ValueError("网口加载需要 --packed, 不能同时复用 DDR")
        net_load.preflight(board, upload_nic)
    if reuse and volume is None:
        raise ValueError("只有压缩盘支持复用")
    if volume is not None and (hdd or remote or chs or volume.ram != ram):
        raise ValueError("压缩盘已指定内存和 CHS, 不能和其它硬盘同时用")
    chs = volume.chs if volume else geometry(hdd, chs)
    # 先检查位流, 参数写错时别停掉正在运行的 PC.
    if ethernet and board.register(11) >> 112 != 0x4e45:
        raise RuntimeError("请先下载带网卡的整机位流, 见 make program-wire")
    packet = None
    if volume:
        packed.info(board, healthy=False)
        cursor = volume.current_cursor(board, verify) if reuse else volume.first
        packet = volume.config(cursor)
    config = list(setup(hz, ram, chs, floppy is not None, remote, ethernet=ethernet, packed=packet))
    images = [(BIOS, 65536), (VGABIOS, 32768)]
    if floppy is not None:
        images.append((floppy, 1474560))
    for path, size in images:
        if path.stat().st_size != size:
            raise ValueError(f"{path.name} 应为 {size} 字节")

    board.register(0, 0)
    # 本地硬盘和 RAM 一起清零, 上传时可跳过大段空白扇区.
    total = (ram << 20) + (0 if remote or volume else math.prod(chs) * 512)
    board.register(5, total >> 4)
    start = time.monotonic()
    while board.register(5):
        if time.monotonic() - start > 60:
            raise TimeoutError("DDR 清零超时")
        time.sleep(0.01)
    print(f"已清零 {total >> 10} KiB, {time.monotonic()-start:.2f} s, CHS {chs}", flush=True)
    upload(board, BIOS, 0xf0000, verify)
    upload(board, VGABIOS, 0xc0000, verify)
    if floppy is not None:
        upload(board, floppy, FD_BASE, verify)
    if volume:
        if reuse:
            print(f"复用 DDR 内的盘, 已写 {cursor-volume.first} 页", flush=True)
        else:
            # 最后才写盘头. 中途掉线时, 复用检查能认出没传完的盘.
            board.write(volume.base, bytes(16))
            if upload_nic:
                net_load.upload(board, upload_nic, volume, verify)
            else:
                upload(board, volume.path, volume.base, verify, offset=packed.PAGE)
            board.write(volume.base, volume.header)
            if board.read(volume.base, packed.PAGE) != volume.header:
                raise IOError("压缩盘头回读不一致")
    elif not hdd:
        for sector, part in scratch_disk():
            board.write((ram << 20) + 512 * sector, part)
    if hdd and not remote:
        upload(board, hdd, ram << 20, verify, cleared=True)
    for addr, data in payloads:
        aligned = data + bytes(-len(data) % 16)
        board.write(addr, aligned)
        if verify and board.read(addr, len(aligned)) != aligned:
            raise IOError(f"Linux 在 {addr:08x} 处回读不一致")
        print(f"Linux {addr:08x} 已传 {len(data)} 字节", flush=True)
    if volume:
        board.registers(config[:-1])
        volume.check_config(board, cursor)
        board.register(*config[-1])
    else:
        board.registers(config)
    if board.register(0) & 0xffff != config[-1][1]:
        raise IOError("启动控制字回读不匹配")
    print(f"CPU 已运行, {hz} Hz", flush=True)
    return chs


def read_console(board):
    # 先读一个字节看剩余长度, 再成批取出. 每读一次就会弹出一个字符.
    overflow = False
    out = bytearray()
    # 客户机一直打印也得让主机有机会处理已经取走的内容.
    while len(out) < 16384:
        data = board.register(7)
        overflow |= bool(data & (1 << 24))
        if not data & 0x100:
            break
        out.append(data & 255)
        left = ((data >> 9) & 0x7fff) - 1
        while left > 0:
            replies = board.batch([board.packet(3, 7)] * min(96, left))
            out.extend(item[0] for item in replies if item[1] & 1)
            left -= len(replies)
    return bytes(out), overflow


def console(board):
    data, overflow = read_console(board)
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
    if overflow:
        print("COM1 输出曾经溢出", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial")
    parser.add_argument("--divisor", type=int, default=0, help="TCK = 30 MHz / (1 + divisor)")
    parser.add_argument("--client", action="store_true", help="借用正在供盘的进程")
    parser.add_argument("--socket", type=Path, default=ide_host.SOCKET, help="供盘进程的本地管理口")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="读 CPU 和外设计数器")
    sub.add_parser("stop", help="让 PC 保持复位并显示彩条")
    sub.add_parser("console", help="取走 COM1 及调试端口的输出")
    start = sub.add_parser("boot", help="复位并启动, 不带参数就从仓库里的 FreeDOS 软盘启动")
    start.add_argument("--ram", type=int, help="内存 MiB, 默认取压缩盘参数或 32")
    medium = start.add_mutually_exclusive_group()
    medium.add_argument("--floppy", type=Path)
    medium.add_argument("--kernel", type=Path, help="用引导软盘启动 i486 bzImage")
    start.add_argument("--initrd", type=Path, help="Linux 初始文件系统")
    start.add_argument("--append", default=bzboot.CMDLINE, help="Linux 命令行")
    start.add_argument("--ethernet", action="store_true", help="启用板载网口, NE2000 在 0x300 和 IRQ10")
    drive = start.add_mutually_exclusive_group()
    drive.add_argument("--hdd", type=Path, help="原始 IDE 硬盘镜像, 默认从硬盘启动")
    drive.add_argument("--packed", type=Path, help="把打包好的 IDE 盘加载到 DDR, 运行时由 PL 解压")
    start.add_argument("--upload-nic", metavar="IFACE", help="从指定网口快速传压缩盘, 需 AF_PACKET")
    start.add_argument("--reuse", action="store_true", help="沿用 DDR 里的同一压缩盘和客机写入")
    save = sub.add_parser("save", help="客机关机后把压缩盘的写入合并到一份新镜像")
    save.add_argument("volume", type=Path, help="原来的压缩盘")
    save.add_argument("dest", type=Path, help="另存的原始硬盘镜像")
    start.add_argument("--remote", action="store_true", help="留在前台, 通过下载器按需供盘")
    start.add_argument("--writeback", action="store_true", help="把主机供盘时的改动写回原始镜像")
    start.add_argument("--chs", type=int, nargs=3, metavar=("C", "H", "S"))
    start.add_argument("--verify", action="store_true", help="逐字节核对上传内容")
    for action in ("key", "type"):
        entry = sub.add_parser(action, help="按组合键" if action == "key" else "输入英文文本")
        entry.add_argument("--delay", type=float, default=0.04, help="每键间隔秒数")
        if action == "key":
            entry.add_argument("--hold", type=float, default=0.08, help="按住后再松开的秒数")
            entry.add_argument("keys", nargs="+", help="如 alt+f4 enter")
        else:
            entry.add_argument("text")
            entry.add_argument("--enter", action="store_true")
    move = sub.add_parser("mouse", help="相对位移, 向右和向下为正")
    move.add_argument("dx", type=int)
    move.add_argument("dy", type=int)
    move.add_argument("--buttons", type=int, choices=range(8), default=0, help="左 1, 右 2, 中 4")
    move.add_argument("--click", action="store_true", help="移动后松开按键")
    args = parser.parse_args()
    payloads = []
    if args.action == "boot":
        if args.upload_nic and (not args.packed or args.reuse):
            parser.error("--upload-nic 和 --packed 一起用, 不能同时复用 DDR")
        if args.reuse and not args.packed:
            parser.error("--reuse 需要 --packed")
        volume = packed.Volume(args.packed) if args.packed else None
        if args.ram is None:
            args.ram = volume.ram if volume else 32
        if args.kernel:
            if not bzboot.LOADER.is_file():
                parser.error("请先运行 make linux-loader")
            args.floppy = bzboot.LOADER
            if args.ethernet and not any(x.startswith("ether=") for x in args.append.split()):
                args.append += " ether=10,0x300,eth0"
            payloads = list(bzboot.parts(args.kernel, args.initrd, args.append, args.ram))
        elif args.initrd:
            parser.error("--initrd 需要 --kernel")
        if args.client:
            parser.error("先通过 stop 结束上一轮主机供盘")
        if args.remote and not args.hdd:
            parser.error("--remote 需要 --hdd")
        if args.writeback and not args.remote:
            parser.error("--writeback 只用于主机供盘")
    connection = ide_host.Client(args.socket) if args.client else Board(args.serial, args.divisor)
    with connection as board:
        if args.action == "boot":
            floppy = args.floppy or (None if args.hdd or volume else FLOPPY)
            if args.remote:
                with args.hdd.open("r+b" if args.writeback else "rb") as file:
                    chs = boot(board, args.ram, floppy, args.hdd, args.chs, True, args.verify,
                               payloads, ethernet=args.ethernet)
                    ide_host.serve(board, ide_host.Drive(file, math.prod(chs)), args.socket)
            else:
                boot(board, args.ram, floppy, args.hdd, args.chs, verify=args.verify,
                     payloads=payloads, ethernet=args.ethernet, volume=volume, reuse=args.reuse,
                     upload_nic=args.upload_nic)
        elif args.action == "save":
            pages = packed.Volume(args.volume).save(board, args.dest)
            print(f"取回 {pages} 页, 已另存 {args.dest}, {args.dest.stat().st_size} 字节")
        elif args.action == "status":
            status(board)
        elif args.action == "stop":
            board.register(0, 0)
        elif args.action == "console":
            console(board)
        elif args.action == "key":
            keyboard(board, (k.split("+") for k in args.keys), args.delay, args.hold)
        elif args.action == "type":
            keyboard(board, text_keys(args.text + ("\n" if args.enter else "")), args.delay)
        elif args.action == "mouse":
            mouse(board, args.dx, args.dy, args.buttons, args.click)


if __name__ == "__main__":
    main()
