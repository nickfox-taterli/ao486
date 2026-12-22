#!/usr/bin/env python3
"""用同一条 SSH 连接把主机浏览器接到 PRX100, 并让 PRX100 访问 Z7 客机."""
import argparse
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys

RELAY = Path(__file__).resolve().parents[1]/"net/relay.py"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--board", default=os.getenv("Z7_BOARD"), help="Zynq 的 SSH 登录名和地址")
    p.add_argument("--port", type=int, default=8048, help="本地浏览器端口")
    p.add_argument("--native",action="store_true",help="Z7 Go 管理台已接管双机网口, 只转发本机 HDMI 页")
    args = p.parse_args()
    if not args.board or not 1 <= args.port <= 65535:
        p.error("请设置 --board 或 Z7_BOARD, 并提供有效的本地端口")
    forward = f"127.0.0.1:{args.port}:192.0.2.86:80"
    task = RELAY.read_text()
    if args.native:
        task = 'import sys\nprint("Z7 已接通, 管理台负责双机网口")\nsys.stdin.buffer.read()'
    cmd = ["ssh", "-T", "-oBatchMode=yes", "-oExitOnForwardFailure=yes",
           "-oServerAliveInterval=10", "-oServerAliveCountMax=3", "-L", forward,
           "--", args.board, "python3 -u -c "+shlex.quote(task)]
    print(f"浏览器使用 http://127.0.0.1:{args.port}/ , Ctrl+C 断开", file=sys.stderr, flush=True)
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, start_new_session=True) as proc:
        stopping = False

        def finish(*_):
            nonlocal stopping
            stopping = True

        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, finish)
        while not stopping:
            try:
                return proc.wait(timeout=.25)
            except subprocess.TimeoutExpired:
                pass
        # 先让 ARM 正常撤掉地址. 如果还有半开的转发连接, SSH 可能一直等到 TCP 超时.
        proc.stdin.close()
        try:
            return proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
