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
        # 首包可能等到 Win95 换页或做完后台写盘才发. 拿到请求再连 486,
        # 避免客机 3 秒等待读取的时间提前耗尽. 转发的每个字节都来自原连接.
        first = await asyncio.wait_for(client.read(16384), 30)
        if not first:
            return
        response, server = await asyncio.open_connection("127.0.0.1", PORT)
        server.write(first)
        await asyncio.wait_for(asyncio.gather(copy(client, server), copy(response, reply)), 45)
    except (OSError, asyncio.TimeoutError) as e:
        print("转发中断,", e, file=sys.stderr, flush=True)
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
        # Linux 和 Win95 从 NE2000 的 PROM 取地址的方式不同. 换系统时只刷新这一台的动态记录.
        subprocess.run(["ip", "-4", "neigh", "flush", "to", PEER+"/32", "dev", "eth0"], check=True)
        async with await asyncio.start_server(relay, LOCAL, PORT, backlog=4):
            # 标准输出只发一次就绪信号. SSH 开好本地端口时, 临时路由还不一定装好了.
            print("Z7 已接通,", f"{PEER} -> {LOCAL}:{PORT} -> 127.0.0.1:{PORT}", flush=True)
            await stop.wait()
    finally:
        address("del")
        print("Z7 临时地址已撤掉", file=sys.stderr, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
