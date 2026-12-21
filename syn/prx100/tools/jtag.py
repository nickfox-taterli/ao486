"""PRX100-D 板载 FT2232H 的 A 通道, 只用单片 Artix-7 的 USER1 链."""

import struct
import time

import usb.core
import usb.util


class Jtag:
    # 每次交互从 Idle 出发并回到 Idle. 最后一位交给 TMS 指令一起移走.
    IDLE = bytes.fromhex("4b 06 3f")
    SHIFT = bytes.fromhex("4b 02 01")
    EXIT = bytes.fromhex("4b 02 03")
    USER1 = bytes.fromhex("4b 03 03 1b 04 02") + EXIT
    PACKET = SHIFT + bytes.fromhex("39 13 00")
    WRITE = SHIFT + bytes.fromhex("19 13 00")
    NOP = bytes(20)

    def __init__(self, serial=None, divisor=1):
        self.serial = serial
        self.divisor = divisor

    def __enter__(self):
        devices = [d for d in usb.core.find(find_all=True, idVendor=0x0403, idProduct=0x6010)
                   if "Digilent" in d.product and (not self.serial or d.serial_number == self.serial)]
        if len(devices) != 1:
            raise RuntimeError("需要一个 Digilent FT2232H, 有多个时请指定序列号")
        self.dev = devices[0]
        self.attached = self.dev.is_kernel_driver_active(0)
        if self.attached:
            self.dev.detach_kernel_driver(0)
        try:
            usb.util.claim_interface(self.dev, 0)
            for request, value in [(0, 0), (11, 0), (9, 1), (11, 0x020b), (0, 1), (0, 2)]:
                self.dev.ctrl_transfer(0x40, request, value, 1)
            # 关闭五分频和回环, 按 Digilent 下载器接线打开输出.
            init = bytes.fromhex("8a 97 8d 85 80 e8 eb 82 00 60 86") + struct.pack("<H", self.divisor)
            raw = self.exchange(init + self.IDLE + self.SHIFT + b"\x28\x03\x00" + self.EXIT, 4)
            self.idcode = int.from_bytes(raw, "little")
            if self.idcode & 0x0fffffff != 0x03631093:
                raise RuntimeError(f"JTAG IDCODE 不对, 读到 {self.idcode:08x}")
            self.exchange(self.USER1)
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *args):
        try:
            self.dev.ctrl_transfer(0x40, 11, 0, 1)
        finally:
            usb.util.release_interface(self.dev, 0)
            if self.attached:
                self.dev.attach_kernel_driver(0)
            usb.util.dispose_resources(self.dev)

    def exchange(self, command, size=0):
        if size:
            command += b"\x87"
        if self.dev.write(2, command) != len(command):
            raise IOError("JTAG 命令没写完")
        result = bytearray()
        deadline = time.monotonic() + 2
        while len(result) < size:
            if time.monotonic() > deadline:
                raise TimeoutError(f"JTAG 只回了 {len(result)}/{size} 字节")
            # 每个 USB 包前两字节是 FTDI 状态, 不属于扫描数据.
            raw = self.dev.read(0x81, 4096, timeout=2000)
            for i in range(0, len(raw), 512):
                result.extend(raw[i + 2:i + 512])
        if len(result) != size:
            raise IOError("JTAG 回包长度不对")
        return bytes(result)

    def scan(self, packets):
        if len(packets) > 128 or any(len(p) != 20 for p in packets):
            raise ValueError("一次最多 128 包, 每包 20 字节")
        raw = self.exchange(b"".join(self.PACKET + p + self.EXIT for p in packets), 20 * len(packets))
        return [raw[i:i + 20] for i in range(0, len(raw), 20)]
