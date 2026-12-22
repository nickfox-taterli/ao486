#!/usr/bin/env python3
"""同一块 Z7 上轮流启动同一份 Win95 盘, 用 E9, ARM 时钟和原始显存核对结果."""
import argparse
from functools import partial
import json
import lzma
import os
from pathlib import Path
import re
import shlex
import statistics
import subprocess

from check_race import check, render, STAGES
from check_mandel import check as check_mandel
from race_board import command, D
from run import Board, HOME

HERE=Path(__file__).resolve().parent


def schedule(n):
    for i in range(n):
        for cpu in (('tcg','pl') if i%2 else ('pl','tcg')):
            yield cpu,f'{cpu}-{i+1}'


def options(cpu,run):
    return argparse.Namespace(cpu=cpu,disk=run['disk'],ram=128,a9=run['a9'],tb=run['tb'],vbe_hp=run['vbe_hp'],coop=run.get('coop',False))


def trial(b,cpu,run,folder):
    cfg=options(cpu,run)
    args=['python3','-u','race_board.py',cpu,'--disk',cfg.disk]
    if run.get('mandel'):
        args.append('--coop' if cfg.coop else '--mandel')
    if cpu=='pl' and cfg.vbe_hp:
        args.append('--vbe-hp')
    if cpu=='tcg':
        args+=['--tb',str(cfg.tb)]
        if cfg.a9:
            args.append('--a9')
    folder.mkdir(parents=True,exist_ok=True)
    # SSH 来回耗时单列在外, 板上程序用自己的单调时钟标记每行 E9.
    test=f'cd {HOME} && mkdir -p {D} && rm -f {D}/race.* && taskset -c 0 {shlex.join(args)}'
    result=subprocess.run(b.ssh+[test],capture_output=True,timeout=550)
    (folder/'timing.log').write_bytes(result.stdout+result.stderr)
    for file in ('race.log','race.json'):
        (folder/file).write_bytes(subprocess.check_output(b.ssh+['cat '+str(D/file)]))
    if result.returncode:
        raise RuntimeError((result.stdout+result.stderr)[-1024:])
    ext='vga' if cpu=='pl' else 'ppm'
    raw=subprocess.check_output(b.ssh+['cat '+str(D/('race.'+ext))])
    (folder/'original.xz').write_bytes(lzma.compress(raw,preset=2))
    render(cpu,raw).save(folder/'frame.png')
    verify_row=partial(check_mandel,coop=run.get('coop',False)) if run.get('mandel') else check
    print(folder.name,verify_row(folder),flush=True)


def measure(a):
    b=Board(a.board)
    if a.coop:
        b.stop()
    hw=b.check()
    if a.coop and not (a.a9 and hw.get('rows')):
        raise SystemExit('协同渲染需要 --a9 和带行计算的 HP0 位流')
    if not hw['hp']:
        raise SystemExit('需要 HP0 位流')
    if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*',a.disk):
        raise SystemExit('请指定板上镜像的文件名')
    qemu='./qemu-a9/bin/qemu-system-i386' if a.a9 else 'qemu-system-i386'
    identify=f'cd {HOME} && test -s {a.disk} && command -v {qemu} && uname -m && sha256sum {a.disk} ao486 "$(command -v {qemu})"'
    def info():
        exe,arch,*lines=b.run(identify).splitlines()
        return dict(exe=exe,arch=arch,hashes={k:line.split()[0] for k,line in zip(('disk','pl','tcg'),lines)})
    a.out.mkdir(exist_ok=True,parents=True)
    b.vbe_rom()
    b.stop()
    b.copy(HERE/'race_board.py')
    run=dict(before=info(),hw=hw,disk=a.disk,vbe_hp=a.vbe_hp,a9=a.a9,tb=a.cache,repeat=a.repeat,mandel=a.mandel,coop=a.coop)
    for cpu,name in schedule(a.repeat):
        print('开始',name,flush=True)
        trial(b,cpu,run,a.out/name)
    run['after']=info()
    (a.out/'run.json').write_text(json.dumps(run,indent=2)+'\n')


def jit_stats(text):
    fields=[re.search(rf'^{k} +([0-9]+(?:/[0-9]+)?)$',text,re.M)
            for k in ('gen code size','TB count','TB flush count','TB invalidate count')]
    if any(v is None for v in fields):
        raise ValueError('缺少 QEMU 的翻译缓存计数')
    used,limit=map(int,fields[0][1].split('/'))
    if not 0<used<=limit or not int(fields[1][1]):
        raise ValueError('翻译缓存大小和实际占用不符')
    return dict(used_bytes=used,capacity=limit,blocks=int(fields[1][1]),
                flushes=int(fields[2][1]),invalidated=int(fields[3][1]))


def verify(out,raw_only=False):
    run=json.loads((out/'run.json').read_bytes())
    if run['before']!=run['after'] or run['before']['arch']!='armv7l':
        raise ValueError('程序或原始盘在对照过程中发生了变化, 或没有在 ARM 板上运行')
    if set(run['before']['hashes'])!={'disk','pl','tcg'} or not all(
            re.fullmatch('[0-9a-f]{64}',s) for s in run['before']['hashes'].values()):
        raise ValueError('缺少程序或磁盘摘要')
    if not run['hw']['hp'] or not 1<=run['repeat']<=10:
        raise ValueError('PL 型号或测试次数不符')
    if run.get('coop') and not (run['mandel'] and run['a9'] and run['hw'].get('rows')):
        raise ValueError('协同计算所需的位流和程序不符')
    groups={'pl':[],'tcg':[]}
    verify_row=partial(check_mandel,coop=run.get('coop',False)) if run.get('mandel') else check
    jit=[]
    for cpu,name in schedule(run['repeat']):
        folder=out/name
        data=json.loads((folder/'race.json').read_bytes())
        if data['cpu']!=cpu or data['cmd']!=['taskset','-c','1']+command(options(cpu,run)):
            raise ValueError(f'{name} 的启动参数不一致')
        if not (folder/'original.xz').is_file():
            raise ValueError(f'{name} 缺少原始显存')
        if cpu=='pl' and data['status']['hz']!=run['hw']['hz']:
            raise ValueError('PL 时钟发生变化')
        raw=(folder/'timing.log').read_text().splitlines()
        times=[(float(m[1]),m[2]) for line in raw if (m:=re.match(r'([0-9.]+) RACE (\w+)',line))]
        if times!=[(t,k) for k,t in data['times'].items()] or raw[-1]!='Win95 PASS':
            raise ValueError(f'{name} 缺少计时原文')
        if run.get('mandel'):
            from_timing=[line.split(' ',1)[1] for line in raw if re.match(r'[0-9.]+ (RACE|COOP) ',line)]
            if from_timing!=[line for line in (folder/'race.log').read_text(errors='replace').splitlines()
                            if line.startswith(('RACE ','COOP '))]:
                raise ValueError(f'{name} 的两份进度原文不一致')
        groups[cpu].append(verify_row(folder,raw_only))
        if cpu=='tcg' and data.get('jit'):
            jit.append(jit_stats(data['jit']))
    summary={}
    for cpu,rows in groups.items():
        summary[cpu]=dict(n=len(rows),
            boot_s=statistics.median(r['boot_s'] for r in rows),
            ready_s=statistics.median(r['ready_s'] for r in rows))
        if run.get('mandel'):
            summary[cpu]['draw_s']=statistics.median(r['draw_s'] for r in rows)
            summary[cpu]['rows_s']=[statistics.median(col) for col in zip(*(r['rows_s'] for r in rows),strict=True)]
        else:
            summary[cpu]['ms']={k:statistics.median(r['ms'][k] for r in rows) for k in STAGES}
    if jit:
        if len(jit)!=run['repeat'] or len({j['capacity'] for j in jit})!=1:
            raise ValueError('翻译缓存统计缺失或大小发生变化')
        summary['tcg']['jit']=jit
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--repeat',type=int,choices=range(1,11),default=3)
    p.add_argument('--disk',help='默认用 race.img, 渲染用 mandel.img')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--coop',action='store_true',help='渲染时让另一侧算迭代, 两边都启动 coop.img')
    mode.add_argument('--mandel',action='store_true',help='比较 Win95 连续渲染, 逐段核对时钟和原始画面')
    p.add_argument('--cache',type=int,choices=(0,8,16,32,64,96,128),default=128)
    p.add_argument('--a9',action='store_true',help='采用 Cortex-A9 专用版 QEMU')
    p.add_argument('--vbe-hp',action='store_true',help='PL 直接访问线性显存')
    p.add_argument('--replay',action='store_true',help='只核对已有结果')
    p.add_argument('--raw-only',action='store_true',help='离线只核对计时和原始显存, 无需 Pillow')
    opt=p.parse_args()
    opt.mandel=opt.mandel or opt.coop
    if opt.disk is None:
        opt.disk='coop.img' if opt.coop else 'mandel.img' if opt.mandel else 'race.img'
    if opt.raw_only and not opt.replay:
        p.error('--raw-only 只适用于离线复核')
    if not opt.replay:
        measure(opt)
    summary=verify(opt.out,opt.raw_only)
    report=opt.out/'summary.json'
    if not opt.replay:
        report.write_text(json.dumps(summary,indent=2)+'\n')
    elif summary!=json.loads(report.read_bytes()):
        raise ValueError('汇总与原始记录不符')
    print(json.dumps(summary,indent=2))
