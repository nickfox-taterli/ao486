#!/usr/bin/env python3
"""给两块板装入 486, 实测端口交换和文件块, 然后保留网页供浏览器操作."""
import argparse
from contextlib import closing, contextmanager, ExitStack
import ctypes
import http.client
import http.server
import io
import json
import re
import threading
import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import time

import bzboot
import check_pair
import ide_host
import pcctl
import packed
import wire
from board import Board

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT/"build"
sys.path.insert(0, str(ROOT.parent))
from z7lite.tools.ctl import Console
from z7lite.tools.run import Board as Zynq
sys.path.pop(0)


def child(cmd, **opts):
    # 子进程单独接收退出信号, Ctrl+C 时按控制台, 隧道, 供盘的顺序清理.
    # Linux 下即使外层脚本被直接杀掉, 也要通知它们释放下载器和临时地址.
    parent = os.getpid()
    prctl = ctypes.CDLL(None).prctl if sys.platform.startswith("linux") else None

    def setup():
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        if prctl and prctl(1, signal.SIGINT, 0, 0, 0):  # PR_SET_PDEATHSIG
            os._exit(125)
        if os.getppid() != parent:
            os._exit(125)

    return subprocess.Popen(cmd, start_new_session=True, preexec_fn=setup, **opts)


def linux(args):
    net = BUILD/"wire"
    payload = tuple(bzboot.parts(net/"bzImage", net/"initramfs.cpio.gz",
                                 bzboot.CMDLINE+" ether=10,0x300,eth0", args.ram))
    with Board(args.serial, 0) as conn:
        pcctl.boot(conn, ram=args.ram, floppy=bzboot.LOADER, payloads=payload,
                   ethernet=True, verify=True)
        prx_ready(conn, args)


def prx_ready(conn, args):
    # 两种系统都在 listen 成功后才发这个标记. 提前连 Win95 端口会反复收到拒绝.
    start = time.monotonic()
    log = bytearray()
    with args.com1.open("wb") as fp:
        while time.monotonic()-start < 240:
            if args.prx_packed:
                packed.info(conn)
            text, overflow = pcctl.read_console(conn)
            log.extend(text)
            fp.write(text)
            fp.flush()
            if overflow or b"PRX HTTP error," in log or b"Kernel panic" in log:
                raise RuntimeError(f"启动时串口溢出或客机出错, 见 {fp.name}")
            if b"PRX HTTP ready," in log:
                nic = wire.info(conn)
                if nic["imr"] and nic["link"] and nic["calibrated"]:
                    print(f"PRX100 客机就绪, {time.monotonic()-start:.2f} 秒, "
                          f"{nic['mac']} {nic['mbps']} Mb/s", flush=True)
                    pcctl.status(conn)
                    return
            time.sleep(.2)
    raise TimeoutError(f"没有收到 PRX100 服务就绪信息, 见 {fp.name}")


def drive_free():
    if not ide_host.SOCKET.is_socket():
        return True
    try:
        with ide_host.Client(ide_host.SOCKET):
            return False
    except (ConnectionRefusedError, FileNotFoundError):
        return True


@contextmanager
def prx(args):
    if not args.skip_program:
        subprocess.run(["openFPGALoader", "-c", "digilent", "--ftdi-serial", args.serial,
                        "--freq", "15000000", args.bit], check=True)
    if args.prx_packed:
        # 除了上传和调试, 硬盘都由 PL 自己处理.
        with Board(args.serial, 0) as conn:
            pcctl.boot(conn, ram=args.ram, floppy=None, volume=args.volume,
                       reuse=args.reuse, ethernet=True, verify=not args.reuse, upload_nic=args.upload_nic)
            prx_ready(conn, args)
        yield None
        return
    if not args.prx_hdd:
        linux(args)
        yield None
        return
    # 供盘进程独占下载器. 计数器, HDMI 检查和键鼠都从它的本地管理口走.
    cmd = [sys.executable, "-u", ROOT/"tools/pcctl.py", "--serial", args.serial,
           "boot", "--remote", "--hdd", args.prx_hdd, "--ethernet", "--verify",
           "--ram", str(args.ram)]
    path = args.out/"drive.log"
    with path.open("wb") as fp, child(cmd, stdout=fp, stderr=fp) as drive:
        print(f"开始给 PRX100 供盘, 读写进度见 {path}", flush=True)
        try:
            start = time.monotonic()
            while time.monotonic()-start < 30:
                if drive.poll() is not None:
                    raise RuntimeError(f"供盘进程已经退出, 见 {path}")
                if ide_host.SOCKET.is_socket():
                    try:
                        with check_pair.management(args) as conn:
                            prx_ready(conn, args)
                    except (ConnectionRefusedError, FileNotFoundError):
                        time.sleep(.5)
                        continue
                    yield drive
                    return
                time.sleep(.5)
            raise TimeoutError(f"PRX100 供盘没有就绪, 见 {path}")
        finally:
            if drive.poll() is None:
                try:
                    with check_pair.management(args) as conn:
                        conn.register(0, 0)
                    drive.wait(timeout=4)
                except (OSError, subprocess.TimeoutExpired):
                    drive.terminate()


class Desk:
    def __init__(self, args):
        self.address = args.desk
        self.session = args.desk_id

    def status(self):
        state = json.loads(check_pair.get(self.address, "/api/status", timeout=6))
        if not state.get("pair") or not state["run"] or state["id"] != self.session:
            raise RuntimeError("Z7 管理台的客机已经变了")
        # QEMU 刚启动时可能还没接好 GP0. 等同一个客机报就绪, 别读上次 PL 留下的文件.
        stats = state.get("bridge") or state.get("pl")
        if not stats or stats["pid"] != state["pid"]:
            return dict(run=True, nic=True, http=False)
        return dict(stats, seconds=state["uptime"])

    def frame(self):
        from PIL import Image
        data = check_pair.get(self.address, "/frame.png", timeout=20)
        self.status()
        frame = Image.open(io.BytesIO(data))
        frame.load()
        return frame

    def close(self):
        pass


def z7_ready(c):
    for _ in range(1200):
        s = c.status()
        if not s["run"] or not s["nic"]:
            raise RuntimeError("Z7 需要启用网卡的客机")
        if s["http"]:
            print(f"Z7-Lite 客机就绪, 已运行 {s['seconds']} 秒, 内存 {s['ram']} MiB", flush=True)
            return
        time.sleep(.5)
    raise TimeoutError("Z7 客机 HTTP 服务未启动")


@contextmanager
def connect(args, drive):
    if args.desk and args.check_only:
        yield None
        return
    link = ROOT/"tools/pair_link.py"
    cmd = [sys.executable, "-u", link, "--board", args.board,"--port",str(args.port)]
    if args.desk:
        cmd.append("--native")
    with child(cmd, stdout=subprocess.PIPE) as proc:
        try:
            # 先等 ARM 确认地址和监听口都可用, 免得第一条连接跑到原来的默认路由.
            if not select.select([proc.stdout], [], [], 15)[0]:
                raise TimeoutError("Z7-Lite 的临时转发没有就绪")
            ready = proc.stdout.readline().decode(errors="replace").rstrip()
            if not ready.startswith("Z7 已接通,"):
                raise RuntimeError(f"Z7-Lite 的临时转发启动失败, {ready}")
            print(ready, flush=True)
            # 用网页本身探测, 这样连 SSH 隧道, 临时地址和客机网口一起检查了.
            start = time.monotonic()
            while time.monotonic()-start < 25:
                if proc.poll() is not None:
                    raise RuntimeError("中转连接提前退出")
                if drive and drive.poll() is not None:
                    raise RuntimeError("供盘进程提前退出")
                try:
                    page = check_pair.get(args.port,"/",timeout=3)
                    if "双机联调".encode() in page:
                        break
                except (OSError, http.client.HTTPException):
                    pass
                time.sleep(1 if drive else .5)
            else:
                raise TimeoutError("无法通过 Z7-Lite 访问 PRX100 的主页面")
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()


def free_port(port):
    try:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            s.bind(("127.0.0.1",port))
    except OSError:
        return False
    return True


@contextmanager
def serve_viewer(cmd, port):
    with child(cmd) as proc:
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError(f"控制台启动失败, 端口 {port}")
                if not free_port(port):
                    break
                time.sleep(.1)
            else:
                raise TimeoutError(f"控制台启动超时, 端口 {port}")
            yield
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                proc.wait()


@contextmanager
def redirect_desk(host):
    # 老版客机网页固定打开 127.0.0.1:7010. 让浏览器直接向板卡取画面和发送输入.
    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?",1)[0]
            if path not in ("/","/frame"):
                self.send_error(404)
                return
            self.send_response(302)
            self.send_header("Location","http://"+host+("/frame.png" if path=="/frame" else "/"))
            self.send_header("Cache-Control","no-store")
            self.end_headers()

        def log_message(self,*args):
            pass

    with http.server.HTTPServer(("127.0.0.1",7010),Target) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def viewer(args):
    with ExitStack() as stack:
        if not args.desk and free_port(7010):
            cmd = [sys.executable, "-u", ROOT.parent/"z7lite/tools/view.py", "--board", args.board]
            if free_port(8086):
                cmd.append("--http")
            stack.enter_context(serve_viewer(cmd, 7010))
        elif not args.desk:
            print("7010 已占用, 沿用当前的 Z7 控制台", flush=True)
        if args.device:
            cmd = [sys.executable, "-u", ROOT/"tools/view.py", "--device", args.device,
                   "--preview-port", str(args.port)]
            cmd.extend(["--client"] if args.client else ["--serial", args.serial])
            stack.enter_context(serve_viewer(cmd, 8042))
        if args.desk:
            stack.enter_context(redirect_desk(args.desk))
        yield


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--board", default=os.getenv("Z7_BOARD"), help="Z7-Lite 的 SSH 目标")
    p.add_argument("--serial", required=True, help="PRX100 下载器的序列号")
    p.add_argument("--port", type=int, default=8048, help="浏览器在本机访问的端口")
    p.add_argument("--device", help="检查并保存 HDMI 画面, 交互模式同时打开 PRX100 控制台")
    p.add_argument("--ram", type=int, help="PRX100 内存 MiB, Linux 默认 64, Win95 默认 32")
    p.add_argument("--z7-ram", type=int, choices=(32,128), help="Z7 客机内存 MiB, Win95 和 GP0 默认 32")
    disk = p.add_mutually_exclusive_group()
    disk.add_argument("--prx-hdd", type=Path, help="本机上装好 PRXPAIR 的 Win95 硬盘, 写入留在内存里")
    disk.add_argument("--prx-packed", type=Path, help="已打包的 Win95 硬盘, 上传后不再需要供盘进程")
    p.add_argument("--upload-nic", metavar="IFACE", help="用主机上这个网口传压缩盘")
    p.add_argument("--reuse", action="store_true", help="保留 PRX100 的已加载压缩盘, 跳过下载位流")
    p.add_argument("--count", type=int, default=5, help="端口测试轮数, 每轮 1024 次")
    p.add_argument("--out", type=Path, default=BUILD/"pair-check")
    p.add_argument("--trace", action="store_true", help="在 Z7 的 eth0 上记录演示流量并复核")
    p.add_argument("--skip-program", action="store_true", help="PRX100 已有带网卡的整机位流")
    p.add_argument("--gp", action="store_true", help="Z7 不用预留 DDR, 启动 GP0 版")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--keep-z7", action="store_true", help="沿用正在 Z7 上服务的客机")
    mode.add_argument("--desk",metavar="HOST:PORT",help="沿用开启 --pair 的 Z7 Go 管理台, 例如 192.168.31.79:7010")
    mode.add_argument("--hdd", help="改从 Z7 上已配置好网页服务的系统盘启动")
    p.add_argument("--check-only", action="store_true", help="验收结束后关闭临时转发")
    a = p.parse_args()
    if a.desk:
        if not re.fullmatch(r"[a-zA-Z0-9.-]+:[0-9]{1,5}",a.desk) or not 1<=int(a.desk.split(":")[1])<=65535:
            p.error("请用 Z7 管理地址和端口, 例如 192.168.31.79:7010")
        if not a.check_only and not free_port(7010):
            p.error("本机 7010 端口已占用, 无法引导浏览器前往板上控制台")
        state=json.loads(check_pair.get(a.desk,"/api/status",timeout=6))
        if not state.get("pair") or not state["run"] or not state["profile"]["web"]:
            p.error("请先在板上启用 --pair, 启动带网页服务的客机")
        a.desk_id=state["id"]
        a.keep_z7=True
    if a.upload_nic and (not a.prx_packed or a.reuse):
        p.error("--upload-nic 和 --prx-packed 一起用, 不能同时复用 DDR")
    if a.upload_nic:
        socket.if_nametoindex(a.upload_nic)
    if a.reuse:
        if not a.prx_packed:
            p.error("--reuse 需要 --prx-packed")
        a.skip_program = True
    if a.prx_packed:
        a.volume = packed.Volume(a.prx_packed)
        if a.ram is not None and a.ram != a.volume.ram:
            p.error("内存大小和压缩盘不一致")
        a.ram = a.volume.ram
    elif a.ram is None:
        a.ram = 32 if a.prx_hdd else 64
    if not a.board or not 1 <= a.port <= 65535 or not 3 <= a.count <= 2048 or not 16 <= a.ram <= 224:
        p.error("请设置 Z7_BOARD 或 --board, 检查端口, 轮数和内存范围")
    if a.keep_z7 and (a.gp or a.z7_ram is not None):
        p.error("--keep-z7 不能同时切换位流或内存")
    if a.z7_ram is None:
        a.z7_ram = 32 if a.gp or a.hdd else 128
    if not drive_free():
        p.error("PRX100 已经在供盘, 请先用 pcctl.py --client stop 结束供盘")
    a.system = None if a.keep_z7 else ("Windows 95" if a.hdd else "Linux")
    a.local_system = "Windows 95" if a.prx_hdd or a.prx_packed else "Linux"
    a.client = bool(a.prx_hdd)
    a.com1 = a.out/"prx.com1"
    if not (a.desk and a.check_only) and (a.port in (7010,8086) or not free_port(a.port)):
        p.error("联调网页端口已占用, 或与 Z7 控制台冲突")
    if a.device and not a.check_only and (a.port == 8042 or not free_port(8042)):
        p.error("PRX100 控制台需要本机 8042 端口")
    a.bit = BUILD/("packed" if a.prx_packed else "wire")/"prx100.bit"
    media = [a.prx_hdd or a.prx_packed] if a.local_system == "Windows 95" else [
        bzboot.LOADER, BUILD/"wire/bzImage", BUILD/"wire/initramfs.cpio.gz"]
    if not a.skip_program:
        media.append(a.bit)
    if not a.keep_z7 and not a.hdd:
        media.append(ROOT.parent/"z7lite/build"/f"net-{a.z7_ram}.az7")
    for file in media:
        if not file.is_file():
            p.error(f"缺少 {file}, 请先构建或使用完整的双机包")
    a.out.mkdir(parents=True,exist_ok=True)
    if not a.keep_z7:
        z = Zynq(a.board)
        z.deploy(hp=not a.gp)
        z.start("disk" if a.hdd else "net", ram=a.z7_ram,
                hdd=a.hdd, port=8086)
    with prx(a) as drive, closing(Desk(a) if a.desk else Console(a.board)) as c:
        z7_ready(c)
        with connect(a, drive) as proc:
            check_pair.run(a)
            if a.desk:
                print(f"局域网访问 http://{a.desk}/pair/ , 浏览器直接连接 PS",flush=True)
            c.frame().save(a.out/"z7.png")
            with check_pair.management(a) as conn:
                pcctl.status(conn)
                if a.device:
                    from capture import capture_pc
                    capture_pc(conn,a.device,a.out/"prx.png")
                check_pair.drain(conn, a.com1)
            if not a.check_only:
                with viewer(a):
                    suffix = "#hdmi" if a.device else ""
                    print(f"可打开 http://127.0.0.1:{a.port}/{suffix} , Ctrl+C 撤掉临时转发",flush=True)
                    while proc.poll() is None:
                        if drive and drive.poll() is not None:
                            raise RuntimeError("供盘进程已退出")
                        time.sleep(.5)
                    return proc.returncode


if __name__=="__main__":
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, signal.default_int_handler)
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
