#!/usr/bin/env python3
"""让 A9 核对 16 位和 32 位 REP 的结果, 可选 IDE 扇区或普通内存."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import statistics
import subprocess

from check_smc import cmd
from run import Board, BUILD, HOME

MEASURE=r'''
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,time

def sha(name):
    return hashlib.sha256(Path(name).read_bytes()).hexdigest()

def identify():
    return dict(binary=sha(shutil.which(command[0])),disk=sha(disk))

disk,flag=sys.argv[2:4]
command=sys.argv[4:]
record=dict(arch=os.uname().machine,command=command,before=identify(),runs=[])
for single in json.loads(sys.argv[1]):
    env=os.environ.copy()
    if single:
        env[flag]='1'
    else:
        env.pop(flag,None)
    # 等客机自己报到, 不把固件读盘算进来.
    with subprocess.Popen(['timeout','40','taskset','-c','1',*command],env=env,stdout=subprocess.PIPE) as q:
        first=q.stdout.readline()
        a=time.monotonic_ns()
        last=q.stdout.readline()
        b=time.monotonic_ns()
        extra=q.stdout.read()
        rc=q.wait()
    record['runs'].append(dict(single=single,output=(first+last+extra).decode('ascii','replace'),
                               status=rc,elapsed_ns=b-a))
    if rc!=33:
        break
record['after']=identify()
print(json.dumps(record))
'''


def command(a9,disk='burst.img'):
    args=cmd(a9)
    args[-1]=args[-1].replace('smc.img',disk)
    return args


def sequence(n,compare):
    # 两种模式轮流先跑. 磁盘加载和固件启动都在计时区间外.
    return [v for i in range(n) for v in (bool(i%2),not i%2)] if compare else [False]*n


def check(row,a9,n,compare=False,memory=False):
    disk='move.img' if memory else 'burst.img'
    token='MOVE' if memory else 'PIO'
    before=row['before']
    plan=sequence(n,compare)
    if (row['arch']!='armv7l' or row['command']!=command(a9,disk) or row['after']!=before or
            not re.fullmatch('[0-9a-f]{64}',before['binary']) or
            before['disk']!=hashlib.sha256((BUILD/disk).read_bytes()).hexdigest() or
            len(row['runs'])!=len(plan) or not 1<=n<=10 or (compare and not a9)):
        raise ValueError('板型, 程序, 磁盘或测试轮数不符')
    elapsed={True:[],False:[]}
    for r,single in zip(row['runs'],plan,strict=True):
        if (r.get('single',False) is not single or r['status']!=33 or r['output']!=f'Z7 {token} GO\r\nZ7 {token} PASS\r\n' or
                not 0<r['elapsed_ns']<40_000_000_000):
            raise ValueError(f'{token} 自举盘返回异常, {r}')
        elapsed[single].append(r['elapsed_ns']/1e9)
    title='页别名, 覆盖代码, 两次缺页重试和 16 轮清零及复制' if memory else '逐字核对, 4096 个扇区和两次缺页重试'
    print(title+'通过, A9 程序',before['binary'])
    for single,values in elapsed.items():
        if values:
            print(('逐项' if memory else '逐字') if single else '默认','各轮用时',[round(t,6) for t in values],
                  '中位数',round(statistics.median(values),6),'秒')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('--a9',action='store_true')
    p.add_argument('--memory',action='store_true',help='用内存盘测试 MOVS 和 STOS, 默认用 IDE 盘测试 INSW 和 OUTSW')
    p.add_argument('--compare',action='store_true',help='同一份 A9 程序交替启用和关闭 所选的 REP 批量传输')
    p.add_argument('--repeat',type=int,choices=range(1,11),default=5)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out',type=Path)
    mode.add_argument('--replay',type=Path)
    a=p.parse_args()
    if a.compare and not a.a9:
        p.error('--compare 需要 --a9')
    if a.replay:
        row=json.loads(a.replay.read_bytes())
    else:
        disk='move.img' if a.memory else 'burst.img'
        flag='Z7_MOVE_SINGLE' if a.memory else 'Z7_PIO_SINGLE'
        b=Board(a.board)
        b.copy(BUILD/disk)
        args=shlex.join([disk,flag,*command(a.a9,disk)])
        plan=sequence(a.repeat,a.compare)
        script=f'cd {HOME} && taskset -c 0 python3 - {shlex.quote(json.dumps(plan))} {args}'
        raw=subprocess.check_output(b.ssh+[script],input=MEASURE.encode(),timeout=45*len(plan)+15)
        row=json.loads(raw)
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(json.dumps(row,indent=2)+'\n')
    check(row,a.a9,a.repeat,a.compare,a.memory)


if __name__=='__main__':
    main()
