"""这段在 Zynq 的 ARM Linux 上跑. 只把 PRX100 的 TCP 连接送到这台板的客机."""
import asyncio
import signal
import subprocess
import sys

LOCAL = "192.0.2.70"
PEER = "192.0.2.86"
PORT = 8086


async def copy(reader, writer):
    while data := await reader.read(16384):
        writer.write(data)
        await writer.drain()
    writer.write_eof()


async def relay(client, reply):
    server = None
    try:
        if reply.get_extra_info("peername")[0] != PEER:
            return
        response, server = await asyncio.open_connection("127.0.0.1", PORT)
        await asyncio.wait_for(asyncio.gather(copy(client, server), copy(response, reply)), 45)
    except (OSError, asyncio.TimeoutError) as e:
        print("转发中断,", e, flush=True)
    finally:
        reply.close()
        if server:
            server.close()


def address(action):
    # 给这一个对端单独建路由, 让 SSH 转发连 PRX 时自动选到 .70. 不改原来的 DHCP 和网关.
    subprocess.run(["ip", "-4", "address", action, LOCAL, "peer", PEER+"/32",
                    "dev", "eth0"], check=True)


async def main():
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        loop.add_signal_handler(sig, stop.set)
    # SSH 断开或主机程序关掉管道时, 马上收起临时地址.
    loop.add_reader(sys.stdin, stop.set)
    address("add")
    try:
        async with await asyncio.start_server(relay, LOCAL, PORT, backlog=4):
            print("Z7 已接通,", f"{PEER} -> {LOCAL}:{PORT} -> 127.0.0.1:{PORT}", flush=True)
            await stop.wait()
    finally:
        address("del")
        print("Z7 临时地址已撤掉", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
