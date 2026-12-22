#!/usr/bin/env python3
"""在同一块 7010 上交错跑 PL 和 TCG, 只比较同一个引导盘实测的结果."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import statistics
import subprocess
import sys

from run import Board, BUILD, HOME
sys.path.insert(0, str(BUILD.parents[1]/'prx100/tools'))
import bench
sys.path.pop(0)

# 在板上读串口并取单调时钟. 主机收 SSH 结果的延迟不会算进 486 的成绩.
MEASURE = r"""
import hashlib, json, os, platform, select, shutil, subprocess, sys, time
from pathlib import Path

disk='compare.img'
d=Path('/dev/shm/ao486')
args={
 'pl':['./ao486','--ram','32','--hdd',disk],
 'tcg':['qemu-system-i386','-M','isapc','-accel','tcg,thread=single','-cpu','486,-fpu',
        '-m','32','-display','none','-monitor','none','-serial','stdio','-net','none',
        '-boot','c','-vga','none','-device','isa-vga,vgamem_mb=8',
        '-drive','file='+disk+',if=ide,format=raw,snapshot=on']
}
if int(sys.argv[2]):
    args['tcg'][args['tcg'].index('tcg,thread=single')]+=f',tb-size={sys.argv[2]}'
out=dict(machine=platform.machine(),sha256=hashlib.sha256(Path(disk).read_bytes()).hexdigest(),
         emulator=shutil.which('qemu-system-i386'),
         qemu=subprocess.check_output(['qemu-system-i386','--version'],text=True).splitlines()[0],
         args=args, runs=[])
def programs():
    return {key:hashlib.sha256(Path(shutil.which(a[0])).read_bytes()).hexdigest() for key,a in args.items()}
out['before']=programs()
for i in range(int(sys.argv[1])):
    for core in (['tcg','pl'] if i%2 else ['pl','tcg']):
        cmd=['taskset','-c','1']+args[core]
        raw=bytearray()
        begin=time.monotonic()
        start=None
        with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=sys.stderr) as child:
            try:
                while True:
                    if time.monotonic()-begin>35 or not select.select([child.stdout],[],[],12)[0]:
                        raise TimeoutError('串口等不到数据')
                    data=os.read(child.stdout.fileno(),8192)
                    now=time.monotonic()
                    raw.extend(data)
                    if not data or b'BENCH FAIL' in raw:
                        raise RuntimeError(raw)
                    if start is None and b'\r\nGO\r\n' in raw:
                        start=now
                    if b'BENCH PASS\r\n' in raw:
                        break
                result=dict(core=core,serial=raw.decode("ascii"),elapsed=round(now-start,6),
                            boot=round(start-begin,6))
                if core=='pl':
                    st=json.loads((d/'status').read_bytes())
                    if st['pid']!=child.pid or not st['hp'] or st['ide_read']!=4 or not st['run']:
                        raise ValueError('状态和刚启动的 486 不一致')
                    result['hz']=st['hz']
                out['runs'].append(result)
            finally:
                child.terminate()
                try: child.wait(3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
out["after"]=programs()
print(json.dumps(out))
"""


def check(record, digest):
    if record['machine'] != 'armv7l' or record['sha256'] != digest:
        raise ValueError('板型或引导盘摘要和本地不同')
    if 'before' in record or 'after' in record:
        if (record['before'] != record['after'] or set(record['before'])!={'pl','tcg'} or
                not all(re.fullmatch('[0-9a-f]{64}',h) for h in record['before'].values())):
            raise ValueError('运行前后板上的两个程序不一致')
    runs = record['runs']
    if not runs or len(runs)%2:
        raise ValueError('没有完整的两种结果')
    rates={r.get('hz') for r in runs if r['core']=='pl'}
    if len(rates)!=1 or not next(iter(rates)):
        raise ValueError('PL 频率缺失或测试中途有变化')
    data = dict(pl=[], tcg=[])
    for i, row in enumerate(runs):
        core = ('pl', 'tcg', 'tcg', 'pl')[i%4]
        vendor = 'GeniuneAO486' if core == 'pl' else 'GenuineIntel'
        if row['core'] != core or not row['serial'].startswith('CPUID '+vendor+'\r\n'):
            raise ValueError('顺序或 CPUID 不对')
        if not 0 < row['boot'] < 30:
            raise ValueError('启动时间不对')
        result = bench.parse(row['serial'].encode('ascii'),row['elapsed'])
        data[core].append((row, result))
    summary = {}
    for core, entries in data.items():
        ms = [statistics.median(col)*1000/bench.HZ for col in zip(
              *(row for _, run in entries for row in run['ticks']))]
        summary[core] = dict(boot_s=statistics.median(r['boot'] for r,_ in entries),
                             wall_s=statistics.median(r['elapsed'] for r,_ in entries),
                             pit_s=round(statistics.median(t['total'] for _,t in entries)/bench.HZ,6),
                             median_ms=dict(zip(bench.TESTS,[round(v,3) for v in ms])))
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--repeat',type=int,choices=range(1,11),default=3)
    p.add_argument('--cache',type=int,choices=(0,8,16,32,64,96,128),default=128,help='TCG 翻译缓存的 MiB 数, 0 跟随 QEMU')
    p.add_argument('--a9',action='store_true',help='选用工作目录下的 qemu-a9 版')
    p.add_argument('--replay',action='store_true')
    opt = p.parse_args()
    disk = BUILD/'compare.img'
    digest = hashlib.sha256(disk.read_bytes()).hexdigest()
    path = opt.out/'runs.json'
    if opt.replay:
        record = json.loads(path.read_bytes())
    else:
        b = Board(opt.board)
        prefix=f'test -x {HOME}/qemu-a9/bin/qemu-system-i386 && export PATH={HOME}/qemu-a9/bin:$PATH && ' if opt.a9 else ''
        if not b.check()['hp'] or b.run(prefix+'command -v qemu-system-i386',False) is None:
            raise SystemExit('需要 HP0 位流和板上 qemu-system-x86')
        b.stop()
        b.copy(disk)
        opt.out.mkdir(parents=True,exist_ok=True)
        raw = subprocess.check_output(b.ssh+[f'cd {HOME} && {prefix}taskset -c 0 python3 - {opt.repeat} {opt.cache}'],
                                      input=MEASURE.encode(),timeout=90*opt.repeat)
        record = json.loads(raw)
        path.write_text(json.dumps(record, indent=2)+'\n')
    summary = check(record,digest)
    target = opt.out/'summary.json'
    if opt.replay:
        if summary != json.loads(target.read_bytes()):
            raise SystemExit('统计结果不一致')
    else:
        target.write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    main()
