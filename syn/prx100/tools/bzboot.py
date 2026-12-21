"""按 x86 启动协议安放 32 位 bzImage 和可选的 initramfs."""

from pathlib import Path
import struct

from firmware import FD_BASE

LOADER = Path(__file__).resolve().parents[1] / "build" / "linux.img"
CMDLINE = "console=ttyS0,115200 console=tty0 earlyprintk=serial,ttyS0,115200 noapic nolapic"


def parts(kernel, initrd, command, ram_mib):
    blob = kernel.read_bytes()
    if len(blob) < 0x270 or blob[0x202:0x206] != b"HdrS" or not blob[0x211] & 1:
        raise ValueError("需要 Linux bzImage")
    version = struct.unpack_from("<H", blob, 0x206)[0]
    if version < 0x206 or version >= 0x20c and blob[0x236] & 1:
        raise ValueError("需要 32 位 x86 内核, 启动协议至少为 2.06")
    split = ((blob[0x1f1] or 4) + 1) * 512
    if split > 0x8000 or split >= len(blob):
        raise ValueError("实模式代码长度异常")
    cmd = command.encode("ascii") + b"\0"
    if len(cmd) > min(0x2000, struct.unpack_from("<I", blob, 0x238)[0] + 1):
        raise ValueError("内核命令行过长")

    setup = bytearray(blob[:split])
    setup[0x210] = 0xff
    setup[0x211] |= 0x80
    struct.pack_into("<H", setup, 0x224, 0xde00)
    struct.pack_into("<I", setup, 0x228, 0x8e000)
    ceiling = ram_mib << 20
    if initrd:
        data = initrd.read_bytes()
        ceiling = min(ceiling - 0x200000, struct.unpack_from("<I", setup, 0x22c)[0] + 1)
        ceiling = (ceiling - len(data)) & ~0xfff
        if ceiling <= 0x100000:
            raise ValueError("initramfs 装不下")
        struct.pack_into("<II", setup, 0x218, ceiling, len(data))
        yield ceiling, data
    else:
        struct.pack_into("<II", setup, 0x218, 0, 0)

    limit = 0x100000 + len(blob) - split
    if version >= 0x20a:
        start = struct.unpack_from("<Q", setup, 0x258)[0]
        size = struct.unpack_from("<I", setup, 0x260)[0]
        limit = max(limit, start + size)
    if limit > ceiling:
        raise ValueError("内核解压时没有足够空间, 请增加 --ram")
    yield FD_BASE + 512, bytes(setup)
    yield FD_BASE + 512 + 0xe000, cmd
    yield 0x100000, blob[split:]
