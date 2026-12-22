#!/usr/bin/env python3
"""核对两块板送回的结果. 也可以从保存的记录和数据块离线重跑."""
import argparse
import http.client
import json
import os
from pathlib import Path
import secrets
import struct
import subprocess
import time


def board_state(jtag, address, desk=None):
    from wire import info
    # 单独走管理通道, 不让网页自己证明收发计数.
    bridge=json.loads(get(desk,"/api/status")).get("bridge") if desk else None
    query="cd /opt/ao486 && ./probe --info" if bridge else "cat /dev/shm/ao486/status"
    raw = subprocess.check_output(["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=8",
                                   "--", address, "cat /sys/class/net/eth0/address && "+query], timeout=15)
    mac, status = raw.split(b"\n", 1)
    ps=json.loads(status)
    if bridge:
        bridge["probe"]=ps
        ps=bridge
        verify_bridge(ps)
    control = jtag.register(0)
    card = dict(info(jtag), hz=control >> 32, ram=(control >> 8) & 255, control=control & 65535)
    if control & 32:
        from packed import counters
        card["packed"] = counters(jtag)
    return {"prx": card, "ps": ps, "eth0": mac.decode("ascii")}


def verify_bridge(ps):
    # PS 执行 x86 时, 要再从独立的进程读 PL 计数器. 时间和回复里的数都不能代替这一步.
    hw=ps["probe"]
    if (not hw["hp"] or hw["run"] or not hw["ports"] or not hw["http"] or
            hw["hz"]!=ps["hz"] or hw["exchanges"]!=ps["exchanges"] or not ps["http"]):
        raise ValueError("GP0 端口状态与管理台的记录不一致")


def get(port, route, timeout=60):
    if isinstance(port,str):
        conn = http.client.HTTPConnection(port, timeout=timeout)
        if route not in ("/api/status", "/frame.png"):
            route="/pair"+route
    else:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", route, headers={"Connection":"close"})
        r = conn.getresponse()
        data = r.read()
        if r.status != 200:
            raise RuntimeError(f"{route} 返回 HTTP {r.status}, {data[:100]!r}")
        return data
    finally:
        conn.close()


def verify_probe(row, seed, system, local_system, gp0=False):
    value = seed
    for i in range(1024):
        x = value ^ (i*1777)
        value = ((x << 7 | x >> 25) + 0x01048610) & 0xffffffff
    remote="GenuineIntel" if gp0 else "GeniuneAO486"
    for report, name, vendor in ((row, local_system, "GeniuneAO486"), (row["peer"], system, remote)):
        if (report["system"] != name or report["vendor"] != vendor or
                report["machine"] != "i486" or report["answer"] != f"{value:08x}" or
                report["seed"] != f"{seed:08x}" or report["ram_kib"] <= 0):
            raise ValueError(f"机器信息或结果不符, {report}")
    if row["peer"]["count"] != 1024 or row["peer"]["ok"] is not True:
        raise ValueError("Z7 端口计数或结果不符")


def verify_block(data, seed):
    if len(data) != 65536:
        raise ValueError(f"数据长度不符, 只收到 {len(data)} 字节")
    for i, (v,) in enumerate(struct.iter_unpack("<I", data)):
        a = (i*0x9e3779b9 ^ (i//2) ^ seed) & 0xffffffff
        b = ((a << 11 | a >> 21) ^ (i*0x04860100 + 0x7010)) & 0xffffffff
        if v != b:
            raise ValueError(f"第 {i} 个字有误, 期望 {b:08x}, 实收 {v:08x}")


def verify_memory(board, start, end, system, rows):
    # 旧记录没有 PRX 的内存和时钟. 新记录还要和独立的 JTAG 或 PS 读数对照.
    for key in ("ram", "hz"):
        if start.get(key) != end.get(key):
            raise ValueError(f"{board} 的 {key} 中途变化")
    values = {row["ram_kib"] for row in rows}
    if len(values) != 1:
        raise ValueError(f"{board} 客机报告的总内存中途变化")
    kib = values.pop()
    if "ram" in start:
        # 客机扣除了保留区, Linux 还扣掉内核占用. 这里用随包内核的上限.
        if not 0 <= 1024*start["ram"]-kib < (1024 if system == "Windows 95" else 8192):
            raise ValueError(f"{board} 客机报告 {kib} KiB, 配置为 {start['ram']} MiB")
        print(f"{board} 配置 {start['ram']} MiB, 客机报告 {kib} KiB")


def verify(record, data, system=None, local_system=None):
    rows = record["probes"]
    seeds = record["inputs"]
    if len(rows) < 3 or len(rows) != len(seeds) or seeds[:2] != [0, 0xffffffff]:
        raise ValueError("缺少边界或随机输入")
    if "desk" in record:
        desk=record["desk"]
        if desk["id"]<=0 or desk["before"]<0 or desk["after"]-desk["before"]!=len(rows)+1:
            raise ValueError("Go 转发计数和请求不符")
    system = system or rows[0]["peer"]["system"]
    local_system = local_system or rows[0]["system"]
    if any(s not in ("Windows 95", "Linux") for s in (local_system, system)):
        raise ValueError("未知客机系统")
    gp0=record["before"]["ps"].get("gp0",False)
    for i, (row, seed) in enumerate(zip(rows, seeds)):
        if not 0 <= seed < 2**32:
            raise ValueError("输入超出 32 位")
        verify_probe(row, seed, system, local_system, gp0)
        if (row["request"] != rows[0]["request"]+i or
                row["peer"]["request"] != rows[0]["peer"]["request"]+i or
                row["errors"] != rows[0]["errors"]):
            raise ValueError("两端请求序号中断或校验错误增加")
    verify_block(data, seeds[-1])
    before, after = record["before"], record["after"]
    if before.get("eth0") != after.get("eth0"):
        raise ValueError("Z7 实体网口地址中途变化")
    a, b = before["ps"], after["ps"]
    if gp0!=b.get("gp0",False):
        raise ValueError("对端处理器发生变化")
    if gp0:
        verify_bridge(a)
        verify_bridge(b)
    errors="full" if gp0 else "drops"
    count = b["exchanges"] - a["exchanges"]
    if (a["pid"] != b["pid"] or not all(s["run"] and s["nic"] for s in (a,b)) or
            count != 1024*len(rows) or b["rx"] <= a["rx"] or b["tx"] <= a["tx"] or
            b[errors] != a[errors]):
        raise ValueError("Z7 客机被重启, 端口计数不符或网卡丢包")
    start, end = before["prx"], after["prx"]
    if start.get("control") != end.get("control"):
        raise ValueError("PRX100 开机参数有变化")
    if start.get("control", 0) & 32:
        for state in (start, end):
            disk = state["packed"]
            if (state["control"] & 4 or disk["fault"] or not disk["inflates"] or
                    disk["reads"] < disk["inflates"] or disk["free"] < 0):
                raise ValueError("PRX100 压缩盘没有独立工作或报告了错误")
        print(f"PRX100 使用板上压缩盘, 已解压 {end['packed']['inflates']} 次, "
              f"剩余可写页 {end['packed']['free']}")
    verify_memory("PRX100", start, end, local_system, rows)
    verify_memory("Z7", a, b, system, (row["peer"] for row in rows))
    # RTL 的计数只有 16 位. 发送环和中断都可能绕回零.
    delta = {k: (end[k]-start[k]) & 65535 for k in ("rx", "tx", "irq_count")}
    if (not all(s["present"] and s["enabled"] and s["link"] and s["calibrated"] for s in (start,end)) or
            any(end[k] != start[k] for k in ("bad", "overrun", "missed", "mac", "phy")) or
            not delta["irq_count"] or min(delta["rx"], delta["tx"]) < len(rows)+45):
        raise ValueError(f"PRX100 链路, 中断或丢包计数异常, {delta}")
    cpu="A9 TCG" if gp0 else "PL ao486"
    print(f"PRX100 {local_system} 和 Z7 {system} ({cpu}) 共 {len(rows)} 轮, PS 和 PL 交换 {count} 次")
    print(f"两端 64 KiB 的 16384 个字通过, 用时 {record['block_seconds']:.3f} 秒")
    print(f"PRX100 收 {delta['rx']} 发 {delta['tx']} 中断 {delta['irq_count']}, "
          f"Z7 收 {b['rx']-a['rx']} 发 {b['tx']-a['tx']}, 均无新增丢包")


def management(args):
    # 只看抓包和报告时不用装 PyUSB, 也不必连下载器.
    from board import Board
    import ide_host
    return ide_host.Client(ide_host.SOCKET) if args.client else Board(args.serial, 0)


def drain(jtag, path):
    if path:
        import pcctl
        data, overflow = pcctl.read_console(jtag)
        with path.open("ab") as fp:
            fp.write(data)
        if overflow:
            raise RuntimeError(f"PRX100 串口溢出, 日志不完整, 见 {path}")


def acquire(args):
    desk=getattr(args,'desk',None)
    with management(args) as jtag:
        before = board_state(jtag, args.board,desk)
    # 采样之后关掉管理连接. 使用板内盘时, 网页请求和传文件都不占用下载器.
    port=getattr(args,"desk",None) or args.port
    if isinstance(port,str):
        start=json.loads(get(port,"/api/status"))
        if not start.get("pair") or start["pid"]!=before["ps"]["pid"]:
            raise RuntimeError("请先在 Z7 的 Go 控制台上启用 --pair 并启动联网客机")
    page = get(port,"/")
    if "双机联调".encode() not in page:
        raise ValueError("首页不对")
    inputs = [0, 0xffffffff] + [secrets.randbits(32) for _ in range(args.count-2)]
    probes = []
    for i, seed in enumerate(inputs):
        row = json.loads(get(port,f"/probe/{seed:08x}"))
        verify_probe(row,seed,args.system or row["peer"]["system"],args.local_system or row["system"],before["ps"].get("gp0",False))
        probes.append(row)
        print(f"{i+1:4}  {seed:08x}  {row['answer']}  {row['peer']['system']}",flush=True)
        # Linux 会逐行记录每轮结果. 每隔 64 轮取一次, 给 16 KiB 的串口队列留些空位.
        if args.com1 and (i+1) % 64 == 0:
            with management(args) as jtag:
                drain(jtag, args.com1)
    block_start = time.monotonic()
    data = get(port,f"/block/{inputs[-1]:08x}")
    elapsed = time.monotonic()-block_start
    time.sleep(.65)
    with management(args) as jtag:
        after = board_state(jtag,args.board,desk)
        drain(jtag, args.com1)
    record = dict(before=before,after=after,inputs=inputs,probes=probes,block_seconds=elapsed)
    if isinstance(port,str):
        finish=json.loads(get(port,"/api/status"))
        delta=finish["relays"]-start["relays"]
        if start["id"]!=finish["id"] or delta!=args.count+1:
            raise ValueError(f"板上转发次数与请求数不符, 收到 {delta} 次")
        record["desk"]=dict(id=start["id"],before=start["relays"],after=finish["relays"])
        print(f"Go 管理台直连, ARM 共为 PRX100 转发 {delta} 次")
    args.out.mkdir(exist_ok=True,parents=True)
    (args.out/"pair.json").write_text(json.dumps(record,indent=2)+"\n")
    (args.out/"block.bin").write_bytes(data)
    verify(record,data,args.system,args.local_system)


def run(args):
    if args.trace:
        from pair_trace import capture, evidence
        args.out.mkdir(exist_ok=True,parents=True)
        with capture(args.board,args.out/"pair.pcap"):
            acquire(args)
        evidence(args.out, recheck=False)
    else:
        acquire(args)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial",help="PRX100 下载器序列号")
    p.add_argument("--client", action="store_true", help="从 PRX100 的供盘进程读取 JTAG 计数器")
    p.add_argument("--com1", type=Path, help="压测时取出 PRX100 串口输出并追加到文件")
    p.add_argument("--board",default=os.getenv("Z7_BOARD"),help="Z7 的 SSH 目标")
    p.add_argument("--count",type=int,default=5)
    p.add_argument("--system",choices=["Windows 95","Linux"],help="指定 Z7 客机的系统")
    p.add_argument("--local-system",choices=["Windows 95","Linux"],help="指定 PRX100 客机的系统")
    p.add_argument("--port",type=int,default=8048)
    p.add_argument("--desk",metavar="HOST:PORT",help="直接从板上 Go 管理台进入双机页")
    p.add_argument("--trace",action="store_true",help="用板上 tcpdump 记录板间两条 HTTP 路径并逐条核对")
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out",type=Path,help="把本次验收存到这里")
    mode.add_argument("--replay",type=Path,help="离线重算指定目录的记录")
    args = p.parse_args()
    if args.replay:
        verify(json.loads((args.replay/"pair.json").read_bytes()),
               (args.replay/"block.bin").read_bytes(),args.system,args.local_system)
        if args.trace:
            from pair_trace import evidence
            evidence(args.replay, recheck=False)
    else:
        if not args.board or not 3 <= args.count <= 2048 or not 1 <= args.port <= 65535:
            p.error("请给出 --board 或设置 Z7_BOARD, 次数范围 3 到 2048, 端口 1 到 65535")
        run(args)


if __name__=="__main__":
    main()
