"""大硬盘放在主机上. FPGA 只用一个 8 KiB 窗口交换整批扇区."""

import select
import socket
import time
from pathlib import Path

from board import Board
from firmware import MAILBOX


SOCKET = Path(__file__).resolve().parents[1] / "build" / "pc.sock"


class Drive:
    def __init__(self, file, sectors):
        self.file = file
        self.sectors = sectors
        self.overlay = {}
        self.reads = 0
        self.writes = 0

    def transfer(self, board, request):
        lba = (request >> 32) & 0xffffffff
        count = (request >> 8) & 31
        if not 1 <= count <= 16 or lba + count > self.sectors:
            raise IOError(f"IDE 请求越界, LBA {lba}, 数量 {count}")
        self.file.seek(lba * 512)
        if request & 64:
            data = board.read(MAILBOX, count * 512)
            if self.file.writable():
                self.file.write(data)
                self.file.flush()
            else:
                for i in range(count):
                    self.overlay[lba+i] = data[i*512:(i+1)*512]
            self.writes += count
        else:
            data = bytearray(self.file.read(count * 512).ljust(count * 512, b"\0"))
            for i in range(count):
                if lba+i in self.overlay:
                    data[i*512:(i+1)*512] = self.overlay[lba+i]
            board.write(MAILBOX, data)
            self.reads += count
        board.register(3, 1)


class Client(Board):
    """供盘时下载器被占用, 其它命令可以借同一个本地连接访问管理口."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.sock.settimeout(5)
        try:
            self.sock.connect(str(self.path))
        except BaseException:
            self.sock.close()
            raise
        return self

    def __exit__(self, *args):
        self.sock.close()

    def status(self):
        self.sock.sendall(b"?")
        return self.sock.recv(1)[0]

    def batch(self, packets):
        if not 1 <= len(packets) <= 96:
            raise ValueError("每批需要 1 到 96 条命令")
        self.sock.sendall(b"".join(packets))
        reply = self.sock.recv(1536)
        if len(reply) != len(packets) * 16:
            raise IOError("主机供盘进程回包不完整")
        return [reply[i:i+16] for i in range(0, len(reply), 16)]


def relay(board, conn):
    data = conn.recv(1921)
    if data == b"?":
        conn.sendall(bytes([board.status()]))
    elif data and len(data) % 20 == 0:
        packets = [data[i:i+20] for i in range(0, len(data), 20)]
        conn.sendall(b"".join(board.batch(packets)))
    else:
        return False
    return True


def serve(board, drive, path=SOCKET):
    # 只在本机接收调试命令. 空闲时每毫秒查一遍 IDE, 连续读盘时不等.
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_socket():
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as probe:
            try:
                probe.connect(str(path))
            except ConnectionRefusedError:
                path.unlink()
            else:
                raise RuntimeError(f"已有供盘进程占用 {path}")
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        listener.bind(str(path))
        path.chmod(0o600)
        listener.listen()
        sockets = [listener]
        print(f"主机供盘中, 本地管理口 {path}", flush=True)
        idle = 0
        report = time.monotonic()
        last_reported = (0, 0)
        try:
            while True:
                request = board.register(3)
                if request & 1:
                    drive.transfer(board, request)
                    idle = 0
                else:
                    idle += 1
                for conn in select.select(sockets, [], [], 0.001 if idle > 10 else 0)[0]:
                    if conn is listener:
                        client, _ = listener.accept()
                        client.setblocking(False)
                        sockets.append(client)
                    else:
                        try:
                            if relay(board, conn):
                                continue
                        except (BrokenPipeError, ConnectionResetError, BlockingIOError):
                            pass
                        sockets.remove(conn)
                        conn.close()
                if time.monotonic() - report >= 1:
                    if not board.register(0) & 2:
                        break
                    if last_reported != (drive.reads, drive.writes):
                        last_reported = (drive.reads, drive.writes)
                        print(f"已读 {drive.reads}, 已写 {drive.writes} 扇区", flush=True)
                    report = time.monotonic()
        except KeyboardInterrupt:
            # 供盘没了, 客机下次读盘就会卡住. 一起停掉, 下次可以直接重新启动.
            board.register(0, 0)
        finally:
            for conn in sockets[1:]:
                conn.close()
            path.unlink(missing_ok=True)
            print(f"供盘结束, 共读 {drive.reads}, 写 {drive.writes} 扇区")
