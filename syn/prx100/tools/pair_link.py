#!/usr/bin/env python3
"""用同一条 SSH 连接把主机浏览器接到 PRX100, 并让 PRX100 访问 Z7 客机."""
import argparse
import os
from pathlib import Path
import shlex
import signal
import subprocess

RELAY = Path(__file__).resolve().parents[1]/"net/relay.py"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--board", default=os.getenv("Z7_BOARD"), help="Zynq 的 SSH 登录名和地址")
    p.add_argument("--port", type=int, default=8048, help="本地浏览器端口")
    args = p.parse_args()
    if not args.board or not 1 <= args.port <= 65535:
        p.error("请设置 --board 或 Z7_BOARD, 并提供有效的本地端口")
    forward = f"127.0.0.1:{args.port}:192.0.2.86:80"
    cmd = ["ssh", "-T", "-oBatchMode=yes", "-oExitOnForwardFailure=yes",
           "-oServerAliveInterval=10", "-oServerAliveCountMax=3", "-L", forward,
           "--", args.board, "python3 -u -c "+shlex.quote(RELAY.read_text())]
    print(f"浏览器使用 http://127.0.0.1:{args.port}/ , Ctrl+C 断开", flush=True)
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, start_new_session=True) as proc:
        def finish(*_):
            proc.stdin.close()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, finish)
        return proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())
