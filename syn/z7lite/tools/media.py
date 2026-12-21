#!/usr/bin/env python3
"""复用 PRX100 的软盘引导器, FAT16 空盘和 x86 Linux 启动参数."""
from pathlib import Path
import argparse
import struct
import sys

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'prx100/tools'))
import bzboot
import firmware
sys.path.pop(0)

def scratch(path):
    with path.open('wb') as f:
        c, h, s = firmware.EMPTY_CHS
        f.truncate(c*h*s*512)
        for lba, data in firmware.scratch_disk():
            f.seek(lba*512)
            f.write(data)

def linux(path, kernel, initrd, ram, cmd):
    # 实模式 setup 跟启动扇区放一起. 高端的内核和 initramfs 由 PS 直接放进客机内存.
    disk = bytearray(bzboot.LOADER.read_bytes())
    with path.open('wb') as f:
        f.write(struct.pack('<4sI', b'AZ71', ram))
        for addr, data in bzboot.parts(kernel, initrd, cmd, ram):
            if firmware.FD_BASE <= addr < firmware.FD_BASE+len(disk):
                start = addr-firmware.FD_BASE
                disk[start:start+len(data)] = data
            else:
                f.write(struct.pack('<II', addr, len(data)))
                f.write(data)
        f.write(struct.pack('<II', 0, len(disk)))
        f.write(disk)

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('output', type=Path)
    p.add_argument('--kernel', type=Path)
    p.add_argument('--initrd', type=Path)
    p.add_argument('--ram', type=int, default=32)
    p.add_argument('--append', default=bzboot.CMDLINE)
    p.add_argument('--nic', action='store_true')
    args = p.parse_args()
    if args.nic:
        args.append += ' ether=10,0x300,eth0'
    if args.kernel:
        linux(args.output, args.kernel, args.initrd, args.ram, args.append)
    else:
        scratch(args.output)
