"""PRX100 的管理口, 以字节为单位收发对齐的 DDR 数据."""

import argparse
import random
import struct
import time

from jtag import Jtag


class Board(Jtag):
    # Update-DR 后再给控制器 64 个空闲 TCK, 避免读回前一笔的应答.
    GAP = bytes.fromhex("8f 07 00")

    def __enter__(self):
        super().__enter__()
        try:
            # 位流刚下载完时启动器还在用管理口. 等它交回来再发命令.
            deadline = time.monotonic() + 10
            while self.register(0) == 0x80000000:
                if time.monotonic() > deadline:
                    raise TimeoutError("自启动未结束, 请检查 DDR 校准")
                time.sleep(0.02)
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    @staticmethod
    def packet(op, addr=0, data=bytes(16)):
        if not 0 <= addr < 1 << 24 or len(data) != 16:
            raise ValueError("地址或数据长度不对")
        return data + struct.pack("<I", (op << 24) | addr)

    @staticmethod
    def check(reply):
        flags, count, magic = struct.unpack("<BBH", reply[16:])
        if magic != 0xa486:
            raise IOError(f"没找到 ao486 管理口, 回包 {reply.hex()}")
        if flags & 0x80:
            raise IOError("管理口溢出, 请重新下载并调低 JTAG 频率")
        return flags, count

    def status(self):
        return self.check(self.scan([self.NOP])[0])[0]

    def batch(self, packets):
        if not 1 <= len(packets) <= 96:
            raise ValueError("每批需要 1 到 96 条命令")
        # 最后一包空操作是取回最后的结果. 检查计数器, 传丢一行也不能蒙混过关.
        raw = self.exchange(b"".join(self.PACKET + p + self.EXIT + self.GAP for p in packets)
                            + self.PACKET + self.NOP + self.EXIT, (len(packets) + 1) * 20)
        _, start = self.check(raw[:20])
        result = []
        for i in range(1, len(packets) + 1):
            reply = raw[20 * i:20 * (i + 1)]
            _, count = self.check(reply)
            if count != (start + i) & 255:
                raise IOError(f"第 {i} 笔没收到应答, 计数 {start} -> {count}")
            result.append(reply[:16])
        return result

    def register(self, addr, value=None):
        op = 3 if value is None else 4
        p = self.packet(op, addr, (value or 0).to_bytes(16, "little"))
        return int.from_bytes(self.batch([p])[0], "little")

    def registers(self, items):
        packets = [self.packet(4, addr, val.to_bytes(16, "little")) for addr, val in items]
        for i in range(0, len(packets), 96):
            self.batch(packets[i:i + 96])

    @staticmethod
    def blocks(addr, size):
        if addr < 0 or size < 0 or addr + size > (1 << 28) or (addr | size) & 15:
            raise ValueError("地址和长度须对齐到 16 字节, 范围在 256 MiB 内")
        for base in range(0, size, 1536):
            yield range(base, min(size, base + 1536), 16)

    def read(self, addr, size):
        output = bytearray()
        for offsets in self.blocks(addr, size):
            output.extend(b"".join(self.batch([self.packet(1, (addr + i) >> 4) for i in offsets])))
        return bytes(output)

    def write(self, addr, data):
        for offsets in self.blocks(addr, len(data)):
            self.batch([self.packet(2, (addr + i) >> 4, data[i:i + 16]) for i in offsets])

    def test_full_ram(self):
        # 每 MiB 使用不同的数据, 先填满整片, 再从头核对.
        start = time.monotonic()
        for verify in (False, True):
            rng = random.Random(0x486)
            for i in range(256):
                addr = i << 20
                data = rng.randbytes(1 << 20)
                if verify:
                    actual = self.read(addr, len(data))
                    if actual != data:
                        n = next(j for j, (x, y) in enumerate(zip(data, actual)) if x != y)
                        raise IOError(f"{addr+n:08x} 写入 {data[n]:02x}, 读回 {actual[n]:02x}")
                else:
                    self.write(addr, data)
                if i % 16 == 15:
                    action = "已校验" if verify else "已写入"
                    print(f"{action} {i+1} MiB, 用时 {time.monotonic()-start:.1f} s", flush=True)

    def test_ram(self):
        # 所有地址都写完了再回读, 这样才能捉到高位没接造成的地址重叠.
        probes = [0, 0xffffff0] + [1 << i for i in range(4, 28)]
        rng = random.Random(486)
        patterns = [(a, rng.randbytes(16)) for a in probes]
        for a, data in patterns:
            self.write(a, data)
        for a, data in patterns:
            actual = self.read(a, 16)
            if actual != data:
                raise IOError(f"{a:08x} 写入 {data.hex()}, 读回 {actual.hex()}")
        start = time.monotonic()
        for a in [0, 0x07ff8000, 0x0fff0000]:
            data = rng.randbytes(65536)
            self.write(a, data)
            actual = self.read(a, len(data))
            if actual != data:
                i = next(i for i, (x, y) in enumerate(zip(data, actual)) if x != y)
                raise IOError(f"{a+i:08x} 写入 {data[i]:02x}, 读回 {actual[i]:02x}")
        print(f"DDR3 回读通过, {len(probes)} 个地址探针, 3 x 64 KiB, {time.monotonic()-start:.2f} s")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial")
    parser.add_argument("--divisor", type=int, default=1, help="TCK = 30 MHz / (1 + divisor)")
    parser.add_argument("--test-ram", action="store_true", help="覆盖 DDR 的若干测试区域")
    parser.add_argument("--full", action="store_true", help="覆盖并回读整片 256 MiB DDR")
    args = parser.parse_args()
    with Board(args.serial, args.divisor) as board:
        flags = board.status()
        print(f"IDCODE {board.idcode:08x}, flags {flags:02x}, status {board.register(0):032x}")
        if args.test_ram or args.full:
            if not flags & 1:
                raise RuntimeError("DDR 校准未完成")
            if board.register(0) >> 32:
                board.register(0, 0)
            board.test_ram()
            if args.full:
                board.test_full_ram()


if __name__ == "__main__":
    main()
