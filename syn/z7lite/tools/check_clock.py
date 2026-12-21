#!/usr/bin/env python3
"""让 i486 Linux 自己睡一会儿, 对照客机, ARM 和主机的计时."""
import argparse
import json
import re
from pathlib import Path
import time

from ctl import Console, options


def measure(c, seconds):
    cursor = len(c.ask(b'com1'))
    c.write(f'{{ cat /proc/uptime; echo z7-before; sleep {seconds}; '
            'cat /proc/uptime; echo z7-after; } >/dev/ttyS0\n')
    deadline = time.monotonic() + seconds*2 + 30
    edges = []
    for marker in (b'z7-before', b'z7-after'):
        while time.monotonic() < deadline:
            stream = c.ask(b'com1')[cursor:].replace(b'\r', b'')
            if marker+b'\n' in stream:
                edges.append((time.monotonic(), c.status()))
                break
            time.sleep(.05)
        else:
            raise RuntimeError('等不到串口标记, 请先启动 Linux 并等待 shell')
    (start, a), (end, b) = edges
    if a['pid']!=b['pid'] or not b['run']:
        raise RuntimeError('测量中途客机重启或已退出')
    times = re.findall(rb'^(\d+\.\d+) [\d.]+\nz7-(?:before|after)$', stream, re.M)
    if len(times)!=2:
        raise RuntimeError(f'没有收到完整的 uptime, 收到 {stream!r}')
    # 状态只隔一段时间刷新一次, 所以 PIT 和 ARM 用同一对快照求差值.
    return dict(request=seconds, host=end-start, guest=float(times[1])-float(times[0]),
                ps=b['seconds']-a['seconds'], pit=(b['pit_ticks']-a['pit_ticks'])/1193182,
                serial=stream.decode('ascii', errors='replace'), snapshots=[a,b])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    options(p)
    p.add_argument('--seconds', type=int, default=10)
    p.add_argument('--out', type=Path)
    a = p.parse_args()
    if not 2 <= a.seconds <= 600:
        p.error('请测 2 到 600 秒')
    c = Console(a.board, a.state)
    try:
        m = measure(c, a.seconds)
    finally:
        c.close()
    if a.out:
        a.out.write_text(json.dumps(m, indent=2)+'\n')
    print('客机睡眠 {request} 秒, uptime 差 {guest:.3f} 秒, 主机观察 {host:.3f} 秒'.format(**m))
    print('两次快照相隔 {ps:.3f} 秒, PIT 前进 {pit:.3f} 秒'.format(**m))
    if abs(m['pit']-m['ps'])>.02 or abs(m['host']-m['guest'])>.5+.02*a.seconds \
            or abs(m['guest']-m['request'])>1:
        raise SystemExit('计时偏差超出预期')
    print('时钟核对通过')


if __name__ == '__main__':
    main()
