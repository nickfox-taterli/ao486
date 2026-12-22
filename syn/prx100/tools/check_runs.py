"""离线核对两台机器的内存遍历, Z7 IDE 连续读和 PRX100 的逐帧验收记录."""
import argparse
import json
from pathlib import Path
import re
import statistics


def prx_ddr_time(log):
    if "DDR3 回读通过, 26 个地址探针, 3 x 64 KiB" not in log:
        raise ValueError("缺少短读写和地址线检查")
    rows = re.findall(r"^已(写入|校验) (\d+) MiB, 用时 ([\d.]+) s$", log, re.M)
    expected = [(op, n) for op in ("写入", "校验") for n in range(16, 257, 16)]
    if [(op, int(n)) for op, n, _ in rows] != expected:
        raise ValueError("256 MiB 写入或回读有遗漏")
    times = [0.] + [float(sec) for _, _, sec in rows]
    if not all(x < y for x, y in zip(times, times[1:])):
        raise ValueError("内存测试累计用时异常")
    return times[-1]


def prx_memory(log):
    return f"PRX100 DDR3 256 MiB, 累计 {prx_ddr_time(log)} s"


def z7_memory(log, video=False, watch=None):
    # 先留出低端 1 MiB 让 486 执行程序, 搬到高端再测剩下的部分.
    lines = log.splitlines()
    phases = ((1, "00100000", "08000000"), (3, "00000000", "00100000"))
    if video:
        phases += ((5,"e0000000","e0800000"),)
        seen = re.fullmatch(r"VBE HP0 maps=([0-9]+) soft_ram=4194304 watch=([01]) PASS",
                            lines.pop(8) if len(lines)==11 else "")
        if not seen or int(seen[1])<2048 or (watch is not None and int(seen[2])!=int(watch)):
            raise ValueError("8 MiB 显存直连, 普通内存回退或写通知不符")
    results = []
    for start, low, high in phases:
        for i, op in enumerate(("write", "read")):
            results.append(f"PL phase={start+i} [{low},{high}) {op} ")
        results.append(f"PS phase={start+1} {int(high,16)-int(low,16)} bytes PASS ")
    if (len(lines) != len(results)+1 or not re.fullmatch(r"DDR \+ ao486 \+ ARM 128 MiB, [\d.]+ s PASS", lines[-1])
            or any(not line.startswith(prefix) for line, prefix in zip(lines, results))):
        raise ValueError("128 MiB 的 PL 遍历范围或 PS 读回不对")
    seconds = [float(line.split()[-2]) for line in lines[:-1]]
    total = float(lines[-1].split()[-3])
    if not all(s > 0 for s in seconds) or not abs(total-sum(seconds)) < 0.01:
        raise ValueError("各段用时和全程时间对不上")
    extra=" + 8 MiB 显存" if video else ""
    return f"Z7-Lite DDR 128 MiB{extra}, 累计 {total} s"


def z7_pio(log, hz=None, minimum=1):
    lines=log.splitlines()
    if not 2*minimum<=len(lines)<=18 or len(lines)%2:
        raise ValueError("IDE 测试轮数不完整")
    results=[[],[]]
    sizes=set()
    pattern=(r"IDE (\d+) Hz sectors=(\d+) buffer=([01]) words=(\d+) "
             r"calls=(\d+) PL=(\d+) bytes (\d+\.\d+) s PASS")
    for i,line in enumerate(lines):
        m=re.fullmatch(pattern,line)
        if not m:
            raise ValueError("IDE 测试记录格式错误")
        clock,n,enabled,words,calls,amount=map(int,m.groups()[:6])
        elapsed=float(m[7])
        sizes.add((clock,n))
        if (not clock or (hz is not None and clock!=hz) or not 16<=n<=32768 or n%16 or
                enabled!=(0,1,1,0)[i%4] or words!=n*128 or not 0<elapsed<3600 or
                calls!=n//2*(5 if enabled else 384) or amount!=enabled*505*n):
            raise ValueError("IDE 顺序, 计时或片上读量不对")
        results[enabled].append(elapsed)
    if len(sizes)!=1:
        raise ValueError("IDE 轮次之间改变了频率或扇区数")
    a,b=map(statistics.median,results)
    return f"IDE {clock} Hz, {n} 扇区, 共 {len(lines)//2} 组, 中位用时 {a:.6f} s 和 {b:.6f} s"


def frames(log, mbps, rounds, bursts):
    if rounds < 1 or bursts < 0 or mbps not in (10, 100, 1000):
        raise ValueError("测试速率或次数不对")
    rows = re.findall(r"^第 (\d+) 轮通过, 共 9 种帧长,", log, re.M)
    groups = re.findall(r"^(\d+) 串通过, 每串连续接收 8 个 1514 字节的帧,", log, re.M)
    if list(map(int, rows)) != list(range(1, rounds+1)) or groups != ([str(bursts)] if bursts else []):
        raise ValueError("互发轮次或突发组数不完整")
    states = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    # 换速前可能还有一次状态输出. 看驱动启动后, 测试前后的两次读数.
    if len(states) < 2:
        raise ValueError("找不到网卡计数器")
    first, last = states[-2:]
    for s in (first, last):
        if (s["mbps"] != mbps or s["phy"] != "001cc915" or
                not all(s[k] for k in ("present", "calibrated", "enabled", "link", "full"))):
            raise ValueError("链路速率, 双工模式或 PHY 不对")
    tx = 9*rounds
    counts = ("tx", "rx", "irq_count", "missed", "irq")
    if (any(first[k] for k in counts) or any(last[k] != first[k] for k in ("bad", "overrun")) or
            [last[k] for k in counts] != [tx, (tx+8*bursts)&65535, (2*tx+bursts)&65535, 0, 0]):
        raise ValueError("收发, 中断或错误计数不符")
    return f"{mbps} Mb/s, 发 {tx} 收 {tx+8*bursts} 中断 {2*tx+bursts}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("prx", "z7", "pio", "wire"))
    parser.add_argument("log", type=Path)
    parser.add_argument("--wire", nargs=3, type=int, metavar=("MBPS", "ROUNDS", "BURSTS"))
    args = parser.parse_args()
    if bool(args.wire) != (args.kind == "wire"):
        parser.error("仅 wire 测试需要 --wire 速率 轮数 突发组数")
    check = {"prx": prx_memory, "z7": z7_memory, "pio": z7_pio, "wire": frames}[args.kind]
    print(check(args.log.read_text(), *(args.wire or [])))
