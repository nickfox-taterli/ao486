#!/usr/bin/env python3
"""让 i486 Linux 自己睡一会儿, 对照客机, ARM 和主机的计时."""
import argparse
import json
import re
from pathlib import Path
import time

from ctl import Console, options


def measure(c, seconds):
    cursor = int(c.ask(b'cursor'))
    # 另一个进程也会输出 HTTP 结果. 每个时间和标记放在同一次 echo 里.
    c.write(f'{{ read up rest </proc/uptime; echo z7-before $up; sleep {seconds}; '
            'read up rest </proc/uptime; echo z7-after $up; } >/dev/ttyS0\n')
    deadline = time.monotonic() + seconds*2 + 30
    edges = []
    stream = bytearray()
    for marker in (b'z7-before', b'z7-after'):
        while time.monotonic() < deadline:
            stream.extend(c.serial_since(cursor+len(stream)))
            match = re.search(rb'^'+marker+rb' (\d+\.\d+)\r?\n',stream,re.M)
            if match:
                edges.append((time.monotonic(), c.status(), float(match[1]), match[0]))
                break
            time.sleep(.05)
        else:
            raise RuntimeError('等不到串口标记, 请先启动 Linux 并等待 shell')
    (start, a, t0, first), (end, b, t1, last) = edges
    if a['pid']!=b['pid'] or not b['run']:
        raise RuntimeError('测量中途客机重启或已退出')
    # 状态只隔一段时间刷新一次, 所以 PIT 和 ARM 用同一对快照求差值.
    return dict(request=seconds, host=end-start, guest=t1-t0,
                ps=b['seconds']-a['seconds'], pit=(b['pit_ticks']-a['pit_ticks'])/1193182,
                serial=(first+last).decode('ascii'), snapshots=[a,b])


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
