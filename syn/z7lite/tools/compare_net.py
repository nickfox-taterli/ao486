#!/usr/bin/env python3
"""让 Go 交替启动联网客机. 两边跑相同输入, 从主机量到 HTTP 服务就绪和每次返回的时间."""
import argparse
from contextlib import redirect_stdout
import io
import json
import math
import os
import re
from pathlib import Path
import secrets
import statistics
import time

import check_net
from run import Board, HOME

NAMES={'net':'Linux','www':'Windows 95'}
CORES=('pl','tcg')


def schedule(run):
    for mode in run['modes']:
        for i in range(run['repeat']):
            for cpu in CORES[::-1] if i%2 else CORES:
                yield mode, i, cpu, f'{cpu}-{mode}-{i+1}'


def trial(a, c, b, mode, cpu, folder, seeds):
    if c.ask('status')['run']:
        c.ask('boot',id=c.id,profile='stop')
    monitor=check_net.Desk(a.desk)
    start=time.monotonic()
    s=c.ask('boot',id=c.id,profile=f'{cpu}-{mode}')
    c.id=monitor.id=s['id']
    while time.monotonic()-start<450:
        if monitor.status().get('http'):
            ready=round(time.monotonic()-start,5)
            break
        time.sleep(.2)
    else:
        raise TimeoutError('客机未打开服务端口')
    print(folder.name,'就绪',ready,'秒',flush=True)
    folder.mkdir(parents=True,exist_ok=True)
    def probe():
        return json.loads(b.run(f'cd {HOME} && ./probe --info'))
    with (folder/'check.log').open('w') as log,redirect_stdout(log):
        check_net.check(a.desk,monitor,folder,len(seeds),NAMES[mode],probe if cpu=='tcg' else None,seeds)
    # 取图放到测量之后, 避免把屏幕传输带来的额外负荷算在客机上.
    (folder/'guest.png').write_bytes(check_net.get(a.desk,'/frame.png'))
    state=c.ask('status')
    if state['id']!=c.id or not state['run']:
        raise ValueError('测量期间切换了客机')
    (folder/'session.json').write_text(json.dumps(dict(seconds=ready,status=state),indent=2,ensure_ascii=False)+'\n')
    return state['id']


def files(modes,disk=None):
    names=['ao486','desk-arm','probe','qemu-a9/bin/qemu-system-i386','pc.bin.swap']
    if 'linux' in modes or 'dos' in modes:
        names.append('scratch.img')
    if 'linux' in modes:
        names+=['bzImage','initramfs.cpio.gz','linux-128.az7']
    if 'lab' in modes:
        names+=['bzImage','lab.cpio.gz','lab-128.az7']
    if 'dos' in modes:
        names.append('dos.img')
    if 'bench' in modes:
        names.append('compare.img')
    for kind in ('mandel','coop'):
        if kind in modes:
            names+=[kind+'.img','vgabios-vbe.bin']
    if 'test' in modes:
        names+=['race.img','vgabios-vbe.bin']
    if 'net' in modes:
        names+=['net/bzImage','net/initramfs.cpio.gz','net-128.az7']
    if 'www' in modes:
        names+=['net-vbe.img','vgabios-vbe.bin']
    if disk is not None:
        if disk in ('.','..') or not re.fullmatch('[a-zA-Z0-9._-]+',disk):
            raise ValueError('桌面盘文件名不对')
        names.extend([disk,'vgabios-vbe.bin'])
    return list(dict.fromkeys(names))


def identify(b,modes,disk=None):
    # 大盘摘要会顺序读一次 SD 卡, 在所有对照开始之前和结束之后各做一次.
    names=files(modes,disk)
    raw=b.run(f'cd {HOME} && sha256sum -- '+ ' '.join(names))
    hashes={}
    for line in raw.splitlines():
        digest,path=line.split()
        hashes[path]=digest
    return hashes


def check_files(run,modes,disk=None):
    if 'before' in run or 'after' in run:
        before=run.get('before',{})
        if (before!=run.get('after') or set(before)!=set(files(modes,disk)) or
                not all(re.fullmatch('[0-9a-f]{64}',v) for v in before.values())):
            raise ValueError('位流, 板上程序或启动介质在测试期间发生了变化')


def measure(a):
    from check_resume import Desk
    c=Desk(a.desk)
    b=Board(a.board)
    profiles={p['id'] for p in c.ask('profiles') if not p.get('missing')}
    if any(f'{cpu}-{mode}' not in profiles for cpu in CORES for mode in a.modes):
        raise ValueError('请检查 QEMU 实验端口, HP0 位流和联网启动盘')
    a.out.mkdir(parents=True,exist_ok=True)
    run=dict(count=a.count,modes=a.modes,repeat=a.repeat,sessions=[])
    if a.identify:
        run['before']=identify(b,a.modes)
    current=None
    for mode,i,cpu,name in schedule(run):
        if current!=(mode,i):
            seeds=[0,0xffffffff]+[secrets.randbits(32) for _ in range(a.count-2)]
            current=mode,i
        run['sessions'].append(trial(a,c,b,mode,cpu,a.out/name,seeds))
    if a.identify:
        run['after']=identify(b,a.modes)
    (a.out/'run.json').write_text(json.dumps(run,indent=2)+'\n')


def verify(out):
    run=json.loads((out/'run.json').read_bytes())
    if (not 3<=run['count']<=4096 or not 1<=run['repeat']<=10 or not run['modes'] or
            not set(run['modes'])<=NAMES.keys() or len(set(run['modes']))!=len(run['modes'])):
        raise ValueError('测试轮数或系统不对')
    check_files(run,run['modes'])
    samples,ids,clocks,caches={},[],set(),set()
    prev=None
    for mode,i,cpu,name in schedule(run):
        path=out/name
        data=json.loads((path/'network.json').read_bytes())
        result=json.loads((path/'session.json').read_bytes())
        state,ready=result['status'],result['seconds']
        ids.append(state['id'])
        if (not state['run'] or state['profile']['id']!=cpu+'-'+mode or
                state['board']['arch']!='arm' or state['pid']!=data['after']['pid'] or
                not 0<ready<=450 or not ready<=state['uptime']+2):
            raise ValueError(f'{name} 实板状态或启动时间不符')
        s=data['before']
        if s['ram']!=128 or not s['http'] or (cpu=='tcg')!=bool(s.get('gp0')):
            raise ValueError(f'{name} 内存, 服务或核心不符')
        if cpu=='tcg':
            if not data.get('hardware'):
                raise ValueError('没有独立的 GP0 读数')
            caches.add(state['cache'])
        elif not s['hp'] or (mode=='www' and not s['vbe_hp']):
            raise ValueError('PL 没用上 HP0')
        clocks.add(s['hz'])
        with redirect_stdout(io.StringIO()):
            check_net.verify(data,(path/'block.bin').read_bytes(),NAMES[mode])
        rows=data['probes']
        sequence=[r['seed'] for r in rows]
        if len(sequence)!=run['count'] or (prev==(mode,i) and sequence!=seeds):
            raise ValueError(f'{name} 两边的测试输入不同')
        seeds=sequence
        prev=mode,i
        group=samples.setdefault(cpu+'-'+mode,dict(boot=[],block=[],rtt=[],io=[]))
        group['boot'].append(ready)
        group['block'].append(1000*data['block_seconds'])
        group['rtt'].extend(data['rtt_ms'])
        group['io'].extend(r['ms'] for r in rows)
    if len(set(ids))!=len(ids) or ids!=run['sessions'] or len(clocks)!=1 or len(caches)!=1:
        raise ValueError('会话顺序, PL 时钟或 TCG 缓存变化')
    summary=dict(hz=clocks.pop(),cache_mib=caches.pop())
    for key,g in samples.items():
        rtt=sorted(g['rtt'])
        n=len(rtt)
        summary[key]=dict(n=n,boot_s=statistics.median(g['boot']),port_ms=statistics.median(g['io']),
                          http_ms=round(statistics.median(rtt),3),p99_ms=rtt[math.ceil(.99*n)-1],
                          max_ms=rtt[-1],http_rps=round(1000*n/sum(rtt),2),
                          block_ms=round(statistics.median(g['block']),3))
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--desk',default='z7lite:7010',metavar='HOST:PORT')
    p.add_argument('--board',default=os.environ.get('Z7_BOARD','root@z7lite'))
    p.add_argument('--modes',choices=NAMES,nargs='+',default=list(NAMES))
    p.add_argument('--repeat',type=int,choices=range(1,11),default=3)
    p.add_argument('--count',type=int,default=256)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--identify',action='store_true',help='对照前后在板上计算位流, 程序和介质摘要')
    p.add_argument('--replay',action='store_true')
    args=p.parse_args()
    if not args.replay:
        if not 3<=args.count<=4096 or len(set(args.modes))!=len(args.modes):
            p.error('次数范围为 3 到 4096, 请勿重复指定同一系统')
        measure(args)
    summary=verify(args.out)
    file=args.out/'summary.json'
    if args.replay:
        if summary!=json.loads(file.read_bytes()):
            raise ValueError('汇总结果和原始计数不同')
    else:
        file.write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))
