#!/usr/bin/env python3
"""不需要原盘, 从实板日志核对网线写入, 压缩页计数, 关机导出和第二次启动."""
import argparse
import json
from pathlib import Path
import re

import check_runs
from firmware import FD_BASE


def load(log, size, address):
    rows=[json.loads(line.split(" ",1)[1]) for line in log.splitlines() if line.startswith("网线装盘 ")]
    if len(rows)!=1:
        raise ValueError("装盘次数不符")
    row=rows[0]
    if (not row["verify"] or row["size"]!=size or (row["packets"]-row["extra"])*1024!=size or
            row["address"]!=address or row["mbps"]!=1000 or row["seconds"]<=0 or
            abs(row["mib_s"]-size/1048576/row["seconds"])>.002 or
            row["retries"]<0 or row["extra"]<row["retries"]):
        raise ValueError("装盘地址, 大小, 校验状态或传输速率不对")
    return row


def upload(log):
    before=load(log,16<<20,(32<<20)+1024)
    prefix="两侧哨兵和 JTAG 全部回读通过 "
    after=json.loads(next(line[len(prefix):] for line in log.splitlines() if line.startswith(prefix)))
    state=json.loads(log.splitlines()[-1])
    before.pop("mbps")
    if (not re.fullmatch("[a-f0-9]{64}",after.pop("sha256")) or after.pop("jtag_seconds")<=0 or before!=after or
            state["active"] or not state["verify"] or state["fault"] or
            state["next"]!=state["limit"] or state["next"]*1024!=before["address"]+before["size"]):
        raise ValueError("JTAG 回读与网线传输记录不符")


def disk(folder,hz,previous):
    reg=json.loads((folder/"packed.json").read_bytes())
    boot=(folder/"boot.log").read_text()
    stop=(folder/"before-stop.log").read_text()
    saved=(folder/"save.log").read_text()
    if (reg["state"] or reg["fault"] or reg["hz"]!=hz or reg["ram"]!=32 or
            reg["control"]&0x23!=0x23 or reg["pages"]<262144 or not reg["maps"]>=reg["inflates"]>0 or
            not reg["reads"] or not reg["writes"] or not reg["free"] or reg["used"]<=previous):
        raise ValueError("压缩盘容量, 计数或错误位不符")
    if not previous:
        # 一个 4 KiB 头. 索引和压缩块之后留出可写页, 一直到软盘起始地址.
        size=FD_BASE-(32<<20)-4096-(reg["used"]+reg["free"])*4096
        row=load(boot,size,(32<<20)+4096)
        print(f"网线装载 {size/1048576:.3f} MiB, {row['seconds']} 秒, 重传 {row['retries']} 次")
    elif f"复用 DDR 内的盘, 已写 {previous} 页" not in boot or "网线装盘 " in boot:
        raise ValueError("重启时没有沿用上次的写入")
    match=re.search(r"压缩盘 页 (\d+) .*可写页 已用 (\d+) 剩余 (\d+)  状态 0 错误 0",stop)
    if not match:
        raise ValueError("缺少关机前的计数")
    pages,used,free=map(int,match.groups())
    if (reg["pages"]!=pages or reg["used"]>used or used+free!=reg["used"]+reg["free"] or
            not re.search(fr"取回 {used} 页, .*1073741824 字节",saved)):
        raise ValueError("导出量与板上页数不同")
    return used


def check(path,hz):
    print(check_runs.prx_memory((path/"DDR-256.log").read_text()))
    print(check_runs.frames((path/"packets.log").read_text(),1000,10,4))
    upload((path/"load.log").read_text())
    reuse=(path/"reuse.log").read_text()
    if "PACK4 REUSE PASS" not in reuse or "4 GiB 末尾" not in reuse:
        raise ValueError("缺少 4 GiB 边界和导出检查")
    previous=0
    for name in ("diag95","restart"):
        folder=path/name
        previous=disk(folder,hz,previous)
        print(f"{name} 导出 {previous} 页")
    return previous


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("--hz",type=int,default=50000000)
    arg=p.parse_args()
    check(arg.folder,arg.hz)
