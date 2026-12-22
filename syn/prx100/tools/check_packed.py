"""让 ao486 自己从压缩 IDE 引导, 跨地址边界写盘, 重新开机再读."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import tempfile
import time

import firmware
import packed


def prepare(folder):
    # 只存开头五页, 4 GiB 剩下的空间全由空表项补零.
    mbr = Path("build/pack.img").read_bytes()[:512]
    block = bytearray(random.Random(0xa0486).randbytes(4096))
    block[512:514] = bytes([0x17, 0x17])
    raw = folder/"test.img"
    raw.write_bytes(mbr+bytes(4096-512)+block*2+bytes(4096)+b"K"*4096)
    path = folder/"test.p4k"
    packed.create(raw, path, 16, (16384, 16, 32))
    vol = packed.Volume(path)
    vol.unpack()
    return raw, vol


def simulate(folder, hz, cycles):
    raw, vol = prepare(folder)
    cfg = firmware.setup(hz, vol.ram, vol.chs, floppy=False, packed=vol.config())
    init = folder/"init.cfg"
    init.write_text("".join(f"{addr:x} {data:x}\n" for addr, data in cfg))
    subprocess.run(["build/pack-sim/pc_sim", init, firmware.FLOPPY, str(cycles), vol.path, raw], check=True)
    data = Path("build/pack-sim/console.log").read_bytes()
    if data != b"PACK4 WRITE PASS":
        raise ValueError(f"仿真未通过, 收到 {data!r}")
    print(data.decode())


def verify(raw, disk):
    orig = bytearray(raw.read_bytes())
    orig[9*512:10*512] = b"\x99"*512
    orig[33*512:34*512] = b"\x33"*512
    if disk.stat().st_size != 1 << 32:
        raise ValueError("末扇区写入位置不对")
    with disk.open("rb") as f:
        if f.read(len(orig)) != orig:
            raise ValueError("已写入的共享页, 相邻扇区或引导扇区不符")
        for lba, page in ((0x1ffff8, bytes(3584)+b"\x11"*512), (0x200000, b"\x22"*512+bytes(3584)),
                          (0x7ffff8, bytes(3584)+b"\x77"*512)):
            f.seek(lba*512)
            if f.read(4096) != page:
                raise ValueError(f"LBA {lba} 处的 4 KiB 页不符")


def hardware(folder, serial, divisor):
    import pcctl
    raw, vol = prepare(folder)
    with pcctl.Board(serial, divisor) as board:
        for reuse in (False, True):
            pcctl.boot(board, vol.ram, floppy=None, volume=vol, verify=True, reuse=reuse)
            deadline = time.monotonic()+15
            console = bytearray()
            while time.monotonic() < deadline:
                packed.info(board)
                data, overflow = pcctl.read_console(board)
                console.extend(data)
                if overflow or b"FAIL" in console:
                    raise IOError(f"客机自检失败, 收到 {console!r}")
                if console.endswith(b"PASS"):
                    break
                time.sleep(.1)
            expected = b"PACK4 REUSE PASS" if reuse else b"PACK4 WRITE PASS"
            if console != expected:
                pcctl.status(board)
                raise ValueError(f"没有收到 {expected!r}, 收到 {console!r}")
            print(console.decode())
            stats = packed.counters(board)
            print(json.dumps(stats))
            if (stats["fault"] or stats["state"] or stats["used"] != 5 or
                    stats["writes"] != (0 if reuse else 160) or not stats["inflates"]):
                raise ValueError("读写计数与客机实际命令不符")
            result = folder/("reuse.img" if reuse else "write.img")
            if vol.save(board, result) != 5:
                raise ValueError("改写的页数不对")
            verify(raw, result)
            board.register(0, 0)
        print("两次开机和两次独立导出均通过, 包括 1 GiB 两侧, 4 GiB 末尾和原来共享的页")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial")
    p.add_argument("--divisor", type=int, default=0)
    p.add_argument("--sim", type=int, metavar="HZ", help="改用 Verilator 仿真, 显式给出 CPU 频率")
    p.add_argument("--cycles", type=int, default=12000000)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(dir="build") as d:
        if args.sim:
            simulate(Path(d), args.sim, args.cycles)
        else:
            hardware(Path(d), args.serial, args.divisor)
