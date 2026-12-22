#!/usr/bin/env python3
"""经 SSH 转发或直连板上 Go 管理台检查客机 HTTP 服务, 在主机独立重算端口结果和数据块."""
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
    if isinstance(port,str):
        c = http.client.HTTPConnection(port,timeout=90)
        if path=='/':
            path='/guest/'
    else:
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


class Desk:
    # 不走 SSH, 从板上同一个端口取计数和客机回复, 确认过程中没换过客机.
    def __init__(self,host):
        self.host=host
        self.id=None

    def status(self):
        state=json.loads(get(self.host,'/api/status'))
        if not state['run'] or not state['profile']['web'] or 'pl' not in state:
            raise RuntimeError('请从管理台启动 PL 的网页服务')
        if self.id is not None and self.id!=state['id']:
            raise RuntimeError('检查期间客机被切换了')
        self.id=state['id']
        return state['pl']


def verify_probe(row, seed, system):
    # 用主机自己的移位和加法重算, 不直接相信客机回的 ok.
    v = seed
    for j in range(1024):
        x = v ^ (j*1777)
        v = (((x<<7)|(x>>25))+0x01048610) & 0xffffffff
    if row['system'] != system:
        raise ValueError(f'要求 {system}, 收到 {row["system"]}')
    if (row['vendor']!='GeniuneAO486' or row['machine']!='i486' or row['ok'] is not True or
            row['seed']!=f'{seed:08x}' or row['answer']!=f'{v:08x}' or row['count']!=1024):
        raise ValueError(f'客机报告不符, {row}')


def verify(obj, data, system=None):
    rows = obj['probes']
    if not rows or rows[0]['system'] not in ('Windows 95','Linux'):
        raise ValueError('缺少有效的 486 客机记录')
    status, final = obj['before'], obj['after']
    for i, row in enumerate(rows):
        seed = (0,0xffffffff)[i] if i<2 else int(row['seed'],16)
        if not 0<=seed<=0xffffffff:
            raise ValueError('输入超出 32 位')
        verify_probe(row,seed,system or rows[0]['system'])
    # 下载时用最后一轮的输入生成整个块, 连最后一个字也要核对.
    if len(data)!=65536:
        raise ValueError(f'收到 {len(data)} 字节, 应有 65536 字节')
    for i, (word,) in enumerate(struct.iter_unpack('<I',data)):
        if word!=(i*0x9e3779b9 ^ (i>>1) ^ seed)&0xffffffff:
            raise ValueError(f'第 {i} 个字不符')
    if (not all(s['run'] and s['nic'] for s in (status,final)) or
            final['pid']!=status['pid'] or final['exchanges']-status['exchanges']!=1024*len(rows) or
            final['tx']<=status['tx'] or final['rx']<=status['rx'] or final['drops']!=status['drops']):
        raise ValueError(f'ARM 计数不符或网卡有丢包, 开始 {status}, 结束 {final}')
    print(f"{rows[0]['system']} 共 {len(rows)} 轮, 64 KiB 共 16384 个字全部通过, "
          f"传输 {obj['block_seconds']:.3f} 秒",flush=True)
    print(f"ARM 端口次数增加 {final['exchanges']-status['exchanges']}, "
          f"板上网卡收 {final['rx']-status['rx']} 发 {final['tx']-status['tx']} 帧, "
          "未新增丢包",flush=True)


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
        verify_probe(row,seed,system or row['system'])
        print(f"输入 {seed:08x}, 回答 {row['answer']}, ARM 计时 {row['ms']} ms",flush=True)
        results.append(row)

    t = time.monotonic()
    data = get(port,f'/block/{seed:08x}')
    elapsed = time.monotonic()-t
    time.sleep(.6)
    final = console.status()
    obj = dict(before=status, after=final, probes=results, block_seconds=elapsed)
    verify(obj,data,system)
    (out/'block.bin').write_bytes(data)
    (out/'network.json').write_text(json.dumps(obj,indent=2)+'\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board', default=os.environ.get('Z7_BOARD','root@z7lite'))
    p.add_argument('--port', type=int, default=8086)
    p.add_argument('--desk',metavar='HOST:PORT',help='直连 Go 管理台, 例如 z7lite:7010')
    p.add_argument('--count',type=int,default=3)
    p.add_argument('--system',choices=['Linux','Windows 95'])
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out',type=Path,help='连接板卡验收并保存结果')
    mode.add_argument('--replay',type=Path,help='离线复核目录里的 network.json 和 block.bin')
    a = p.parse_args()
    if a.replay:
        try:
            verify(json.loads((a.replay/'network.json').read_bytes()),(a.replay/'block.bin').read_bytes(),a.system)
        except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
            raise SystemExit(f'网络记录复核失败, {exc}') from None
        return
    if a.count<1 or not 1<=a.port<=65535:
        p.error('次数或端口超出范围')
    a.out.mkdir(exist_ok=True,parents=True)
    if a.desk:
        c=Desk(a.desk)
        for _ in range(900):
            if c.status().get('http'):
                break
            time.sleep(.5)
        else:
            raise TimeoutError('客机 HTTP 服务还没就绪')
        check(a.desk,c,a.out,a.count,a.system)
        (a.out/'guest.png').write_bytes(get(a.desk,'/frame.png'))
        return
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
