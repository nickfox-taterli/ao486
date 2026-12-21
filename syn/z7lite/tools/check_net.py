#!/usr/bin/env python3
"""通过 SSH 转发检查 486 客机里的 HTTP 服务, 在主机独立算端口结果和二进制数据."""
import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

from ctl import Console
from run import Board


@contextmanager
def tunnel(board, remote=8086):
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        local = s.getsockname()[1]
    forward = f'127.0.0.1:{local}:127.0.0.1:{remote}'
    args = board.ssh[:-1]+['-N','-T','-L',forward,'-oExitOnForwardFailure=yes',board.target]
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL)
    try:
        yield local
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def get(port, path):
    # SSH 刚起时本地端口还没就绪. 不额外连一次, 客机是单进程的.
    c = http.client.HTTPConnection('127.0.0.1',port,timeout=90)
    try:
        for i in range(100):
            try:
                c.connect()
                break
            except ConnectionRefusedError:
                if i==99:
                    raise
                time.sleep(.1)
        c.request('GET',path,headers={'Connection':'close'})
        r = c.getresponse()
        if r.status!=200:
            raise IOError(f'{path} 返回 HTTP {r.status}')
        return r.read()
    finally:
        c.close()


def check(port, console, out, count, system=None):
    status = console.status()
    doc = get(port,'/')
    if b'ao486 / Z7-Lite' not in doc:
        raise ValueError('不是客机的主页')
    print('客机主页',len(doc),'字节',flush=True)
    results = []
    for i in range(count):
        seed = (0,0xffffffff)[i] if i<2 else time.time_ns() & 0xffffffff
        row = json.loads(get(port,f'/probe/{seed:08x}'))
        v = seed
        for j in range(1024):
            x = v ^ (j*1777)
            v = (((x<<7)|(x>>25))+0x01048610) & 0xffffffff
        if system and row.get('system')!=system:
            raise ValueError(f'要求 {system}, 收到 {row.get("system")}')
        if (row['vendor']!='GeniuneAO486' or row['machine']!='i486' or not row['ok'] or
                row['seed']!=f'{seed:08x}' or row['answer']!=f'{v:08x}' or row['count']!=1024):
            raise ValueError(f'客机报告不符, {row}')
        print(f"输入 {seed:08x}, 回答 {v:08x}, ARM 计时 {row['ms']} ms",flush=True)
        results.append(row)

    t = time.monotonic()
    data = get(port,f'/block/{seed:08x}')
    elapsed = time.monotonic()-t
    if len(data)!=65536:
        raise ValueError(f'收到 {len(data)} 字节, 应有 65536 字节')
    for i, (word,) in enumerate(struct.iter_unpack('<I',data)):
        if word!=(i*0x9e3779b9 ^ (i>>1) ^ seed)&0xffffffff:
            raise ValueError(f'第 {i} 个字不符')
    (out/'block.bin').write_bytes(data)
    time.sleep(.6)
    final = console.status()
    if (final['pid']!=status['pid'] or final['exchanges']-status['exchanges']!=1024*count or
            final['tx']<=status['tx'] or final['rx']<=status['rx']):
        raise ValueError(f'ARM 计数不符, 开始 {status}, 结束 {final}')
    print(f"64 KiB 共 16384 个字全部通过, 传输 {elapsed:.3f} 秒",flush=True)
    print(f"ARM 端口次数增加 {final['exchanges']-status['exchanges']}, "
          f"板上网卡收 {final['rx']-status['rx']} 发 {final['tx']-status['tx']} 帧",flush=True)
    obj = dict(before=status, after=final, probes=results, block_seconds=elapsed)
    (out/'network.json').write_text(json.dumps(obj,indent=2)+'\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board', default=os.environ.get('Z7_BOARD','root@z7lite'))
    p.add_argument('--port', type=int, default=8086)
    p.add_argument('--count',type=int,default=3)
    p.add_argument('--system',choices=['Linux','Windows 95'])
    p.add_argument('--out',type=Path,required=True)
    a = p.parse_args()
    if a.count<1 or not 1<=a.port<=65535:
        p.error('次数或端口超出范围')
    a.out.mkdir(exist_ok=True,parents=True)
    board = Board(a.board)
    c = Console(a.board)
    try:
        for _ in range(900):
            status = c.status()
            if not status.get('nic') or not status['run']:
                raise RuntimeError('请先启动联网版客机')
            if status.get('http') or ('http' not in status and b'Z7 HTTP ready' in c.ask(b'com1')):
                break
            time.sleep(.5)
        else:
            raise TimeoutError('客机 HTTP 服务还没就绪')
        print(f"已启动 {status['seconds']:.2f} 秒, HTTP 服务就绪",flush=True)
        with tunnel(board,a.port) as port:
            check(port,c,a.out,a.count,a.system)
        c.frame().save(a.out/'guest.png')
    finally:
        (a.out/'guest.com1').write_bytes(c.ask(b'com1'))
        c.close()


if __name__=='__main__':
    main()
