#!/usr/bin/env python3
"""让 A9 运行 IDE 自举盘. 核对 16 位和 32 位 REP 的结果, 单独计时连续扇区校验."""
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
    return dict(binary=sha(shutil.which(command[0])),disk=sha('burst.img'))

command=sys.argv[2:]
record=dict(arch=os.uname().machine,command=command,before=identify(),runs=[])
for single in json.loads(sys.argv[1]):
    env=os.environ.copy()
    if single:
        env['Z7_PIO_SINGLE']='1'
    else:
        env.pop('Z7_PIO_SINGLE',None)
    # 等第一行说明逐字核对已经通过, 这时才计连续读和末尾两次缺页重试的时间.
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


def command(a9):
    args=cmd(a9)
    args[-1]=args[-1].replace('smc.img','burst.img')
    return args


def sequence(n,compare):
    # 两种模式轮流先跑. 磁盘加载和固件启动都在计时区间外.
    return [v for i in range(n) for v in (bool(i%2),not i%2)] if compare else [False]*n


def check(row,a9,n,compare=False):
    before=row['before']
    plan=sequence(n,compare)
    if (row['arch']!='armv7l' or row['command']!=command(a9) or row['after']!=before or
            not re.fullmatch('[0-9a-f]{64}',before['binary']) or
            before['disk']!=hashlib.sha256((BUILD/'burst.img').read_bytes()).hexdigest() or
            len(row['runs'])!=len(plan) or not 1<=n<=10 or (compare and not a9)):
        raise ValueError('板型, 程序, 磁盘或测试轮数不符')
    elapsed={True:[],False:[]}
    for r,single in zip(row['runs'],plan,strict=True):
        if (r.get('single',False) is not single or r['status']!=33 or r['output']!='Z7 PIO GO\r\nZ7 PIO PASS\r\n' or
                not 0<r['elapsed_ns']<40_000_000_000):
            raise ValueError(f'IDE 自举盘返回异常, {r}')
        elapsed[single].append(r['elapsed_ns']/1e9)
    print('逐字核对, 4096 个扇区和两次缺页重试通过, A9 程序',before['binary'])
    for single,values in elapsed.items():
        if values:
            print('逐字' if single else '默认','各轮用时',[round(t,6) for t in values],
                  '中位数',round(statistics.median(values),6),'秒')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('--a9',action='store_true')
    p.add_argument('--compare',action='store_true',help='同一份 A9 程序交替启用和关闭 REP 批量传输')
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
        b=Board(a.board)
        b.copy(BUILD/'burst.img')
        args=shlex.join(command(a.a9))
        plan=sequence(a.repeat,a.compare)
        script=f'cd {HOME} && taskset -c 0 python3 - {shlex.quote(json.dumps(plan))} {args}'
        raw=subprocess.check_output(b.ssh+[script],input=MEASURE.encode(),timeout=45*len(plan)+15)
        row=json.loads(raw)
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text(json.dumps(row,indent=2)+'\n')
    check(row,a.a9,a.repeat,a.compare)


if __name__=='__main__':
    main()
