"""趁 PC 还在复位, 让网线搬整 KiB 的数据到 DDR. 下载器负责下发范围和查进度."""
import argparse
import hashlib
import json
import mmap
import random
import secrets
import socket
import struct
import time

import wire
from firmware import FD_BASE

BLOCK = 1024
MAC = bytes.fromhex("024860010042")
MAGIC = 0x42554c4b01


def status(board):
    raw = board.register(16)
    if raw >> 88 != MAGIC:
        raise RuntimeError("请先下载支持网线装盘的压缩盘位流")
    return dict(active=bool(raw >> 72 & 1), verify=bool(raw >> 73 & 1), fault=raw >> 80 & 15,
                next=raw & 0xffffff, limit=raw >> 24 & 0xffffff, ignored=raw >> 48 & 0xffffff)


def preflight(board, interface):
    if status(board)["active"]:
        raise RuntimeError("网口还在装盘, 可用 net_load.py --cancel 中止")
    # 先检查设备名和权限. 接口填错时不用重启正在运行的客机.
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(wire.TYPE)) as sock:
        sock.bind((interface, wire.TYPE))
        sock.setsockopt(wire.SOL_PACKET, wire.PACKET_QDISC_BYPASS, 1)


def cancel(board):
    if status(board)["active"]:
        board.register(16, 0)
        for _ in range(50):
            if not status(board)["active"]:
                return
        raise IOError("网口未能交还 DDR, 请检查校准状态")


def transfer(board, sock, host, data, address, verify, window=6):
    if (len(host) != 6 or not data or len(data) % BLOCK or address % BLOCK or
            not 0 <= address < address+len(data) <= FD_BASE or not 1 <= window <= 8):
        raise ValueError("装盘范围要在软驱之前, 按 KiB 对齐, 每批最多 8 帧")
    first = address//BLOCK
    limit = first+len(data)//BLOCK
    token = secrets.randbelow(0xffffffff)+1
    params = (int.from_bytes(host, "little")<<80 | token<<48 | int(verify)<<47 |
              limit<<24 | first)
    header = MAC+host+struct.pack("!H", wire.TYPE)+b"AO"+struct.pack("<I", token)
    ack = sent = first
    packets = retries = 0
    start = progress = time.monotonic()
    resend = start
    try:
        board.register(16, params)
        while True:
            state = status(board)
            if state["fault"]:
                raise IOError(f"装盘失败, 1 参数或复位, 2 回读, 3 中止, {state}")
            if (state["limit"] != limit or state["verify"] != verify or
                    not ack <= state["next"] <= sent or state["active"] != (state["next"] < limit)):
                raise IOError(f"装盘进度与已发帧不符, 已发到 {sent}, {state}")
            now = time.monotonic()
            if state["next"] != ack:
                ack = state["next"]
                progress = now
            if ack == limit:
                break
            # MAC 只有八个槽. 已经发过而且还没确认的也算在窗口里.
            if now-progress > 5:
                raise TimeoutError(f"DDR 写入进度停在第 {ack} 块, {state}")
            if sent > ack and now-max(progress, resend) > .012:
                sent = ack
                retries += 1
                resend = now
            while sent < min(limit, ack+window):
                i = (sent-first)*BLOCK
                packet = header+struct.pack("<I", sent)+b"P4KLOAD1"+data[i:i+BLOCK]
                wire.transmit(sock, packet)
                sent += 1
                packets += 1
    except BaseException:
        cancel(board)
        raise
    seconds = time.monotonic()-start
    return dict(address=address, size=len(data), packets=packets, retries=retries,
                extra=packets-(limit-first), ignored=state["ignored"], verify=verify,
                seconds=round(seconds, 4), mib_s=round(len(data)/2**20/seconds, 3))


def handshake(driver, sock, host):
    # 刚下载完位流时 PHY 已经报链路就绪, 交换机可能还没转发第一帧. 用相同随机内容重试.
    hello = host+MAC+struct.pack("!H",wire.TYPE)+b"AO486 DDR "+secrets.token_bytes(36)
    for i in range(16):
        driver.send(hello)
        deadline = time.monotonic()+.35
        while (left := deadline-time.monotonic()) > 0:
            sock.settimeout(left)
            try:
                if sock.recv(2048) == hello:
                    return i
            except TimeoutError:
                break
    raise TimeoutError("没收到 PRX100 发来的装盘握手包, 请检查所选网口和链路")


def send(board, interface, data, address, verify=True):
    if status(board)["active"] or board.register(0) & 65535 or board.register(5):
        raise RuntimeError("请先让 PC 停机, 等待 DDR 交回")
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(wire.TYPE)) as sock:
        sock.bind((interface, wire.TYPE))
        sock.setsockopt(wire.SOL_PACKET, wire.PACKET_QDISC_BYPASS, 1)
        sock.settimeout(3)
        host = sock.getsockname()[4]
        # 用这块板的 NE2000 发一个短包, 让交换机先学到装盘地址, 并确认主机选对了接口.
        driver = wire.Driver(board)
        try:
            driver.prepare()
            for _ in range(120):
                phy = wire.info(board)
                if phy["link"] and phy["full"] and phy["calibrated"]:
                    break
                time.sleep(.1)
            else:
                raise RuntimeError(f"装盘链路未就绪, {phy}")
            attempts = handshake(driver, sock, host)
            if attempts:
                print(f"装盘握手重发了 {attempts} 次", flush=True)
            sock.settimeout(3)
        finally:
            board.register(0, 0)
        result = transfer(board, sock, host, data, address, verify)
    print("网线装盘", json.dumps(dict(result, mbps=phy["mbps"])), flush=True)
    return result


def upload(board, interface, volume, verify):
    with volume.path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as disk:
        with memoryview(disk)[len(volume.header):] as data:
            return send(board, interface, data, volume.base+len(volume.header), verify)


def test(board, interface, mib):
    board.register(0, 0)
    cancel(board)
    base = (32<<20)+BLOCK
    data = random.Random(486).randbytes(mib<<20)
    before, after = base-16, base+len(data)
    left, right = b"L"*16, b"R"*16
    board.write(before, left)
    board.write(after, right)
    result = send(board, interface, data, base)
    if board.read(before, 16) != left or board.read(after, 16) != right:
        raise IOError("目标两侧的哨兵被改写")
    start = time.monotonic()
    if board.read(base, len(data)) != data:
        raise IOError("JTAG 完整回读不一致")
    result.update(sha256=hashlib.sha256(data).hexdigest(), jtag_seconds=round(time.monotonic()-start, 3))
    print("两侧哨兵和 JTAG 全部回读通过", json.dumps(result))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial")
    p.add_argument("--divisor", type=int, default=0)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--cancel", action="store_true", help="取消正在等待网线数据的加载")
    mode.add_argument("--check", metavar="IFACE", help="停机, 用指定接口传测试数据, 再由下载器逐字节比较")
    p.add_argument("--mib", type=int, default=8, choices=range(1, 129), metavar="N")
    a = p.parse_args()
    with wire.Board(a.serial, a.divisor) as b:
        if a.check:
            test(b, a.check, a.mib)
        elif a.cancel:
            cancel(b)
        print(json.dumps(status(b)))
