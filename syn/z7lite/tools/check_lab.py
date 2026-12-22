#!/usr/bin/env python3
"""让两套客机反复编译同一份 C 程序, 还要能正确处理编译错误和源码变化."""
import argparse
import json
import os
from pathlib import Path
import statistics
import time
from check_desk import ENGINES, image
from compare_net import identify, check_files
from run import Board

DEMO=Path(__file__).resolve().parents[1]/'desk/examples/queens.c'
BAD='int main(void){bad syntax;}\n'
ROUNDS=4


def samples():
    code=DEMO.read_text()
    return [(code,11)]*ROUNDS+[(BAD,0),(code.replace('N 11','N 8'),8)]


def fnv(src):
    h=2166136261
    for x in src.encode():
        h=(h^x)*16777619 & 0xffffffff
    return f'{h:08x}'


def check_board(text,n):
    # 检查首解每一行, 列和两条斜线. 总解数和递归次数也要对上.
    lines=text.splitlines()
    a,k={8:(92,2057),11:(2680,166926)}[n]
    if len(lines)!=n+1 or lines[-1]!=f'N={n}   answers={a}   nodes={k}':
        raise ValueError('解数或递归次数不对')
    for y,row in enumerate(lines[:-1]):
        if len(row)!=n or row.count('.')!=n-1 or row.count('Q')!=1:
            raise ValueError(f'第 {y+1} 行没有恰好一个皇后')
    for d in (0,1,-1):
        if len({row.index('Q')+y*d for y,row in enumerate(lines[:-1])})!=n:
            raise ValueError('棋盘上有冲突')


def validate(cpu,sid,seq,src,n,state):
    r=state['lab']
    if (not state['run'] or state['id']!=sid or state['profile']['id']!=cpu+'-lab'
            or state['profile']['memory']!=128 or not r['ready'] or r['busy'] or r['error']
            or r['seq']!=seq or r['hash']!=fnv(src) or r['bytes']!=len(src.encode())):
        raise ValueError('C 客机, 源码或提交序号不符')
    if n:
        check_board(r['output'],n)
        if r['build'] or r['exit'] or not 0<r['size']<1024*1024:
            raise ValueError('客机没有生成并成功运行 ELF')
    elif (r['build']!=1 or r['exit']!=-1 or r['size'] or r['run_ms'] or 'error:' not in r['output']):
        raise ValueError('语法错误未检出或重复运行了上次的程序')
    actual=state['serial'].splitlines()
    line=f"LAB START {seq} {r['hash']} {r['bytes']}"
    done=f"LAB DONE {seq} {r['hash']} {r['build']} {r['exit']} {r['build_ms']} {r['run_ms']} {r['size']}"
    expect=[line]+['| '+v for v in r['output'].splitlines()]+[done]
    if actual[-len(expect):]!=expect:
        raise ValueError('Go 的报告和 COM1 回执不同')
    return r


def until(c,seq):
    end=time.monotonic()+235
    while time.monotonic()<end:
        s=c.ask('status')
        if not s['run'] or s['id']!=c.id or s['lab']['error'] or s['lab']['seq']!=seq:
            raise RuntimeError(str(s)[-600:])
        if s['lab']['ready'] and not s['lab']['busy']:
            return s
        time.sleep(.1)
    raise TimeoutError(s['serial'][-500:])


def exercise(c,cpu,folder):
    folder.mkdir(exist_ok=True,parents=True)
    t=time.monotonic()
    c.id=c.ask('boot',id=c.id,profile=cpu+'-lab')['id']
    boot=until(c,0)
    run=dict(boot_s=round(time.monotonic()-t,6),boot=boot,runs=[])
    print(cpu,'开机',run['boot_s'],flush=True)
    for seq,(src,n) in enumerate(samples(),1):
        t=time.monotonic()
        request=c.ask('source',id=c.id,code=src)
        if not request['busy'] or request['seq']!=seq or request['hash']!=fnv(src):
            raise ValueError('源码提交回执不对')
        state=until(c,seq)
        elapsed=round(time.monotonic()-t,6)
        run['runs'].append(dict(status=state,elapsed_s=elapsed))
        (folder/'session.json').write_text(json.dumps(run,ensure_ascii=False,indent=2)+'\n')
        r=validate(cpu,c.id,seq,src,n,state)
        print(cpu,seq,n,'编译',r['build_ms'],'运行',r['run_ms'],'ms, 往返',elapsed,'s',flush=True)
        if seq==ROUNDS or n==8:
            time.sleep(.35)
            image(c).save(folder/f'queens{n}.png')


def replay(folder,cpu,plan,images):
    run=json.loads((folder/'session.json').read_bytes())
    b=run['boot']
    if (not b['run'] or b['profile']['id']!=cpu+'-lab' or 'LAB READY' not in b['serial'].splitlines()
            or not 0<run['boot_s']<235 or b['lab']['seq'] or not b['lab']['ready']):
        raise ValueError('工作台没有就绪')
    if b['id'] in plan['sessions']:
        raise ValueError('重复客机记录')
    plan['sessions'].append(b['id'])
    rows=[]
    for i,((src,n),item) in enumerate(zip(samples(),run['runs'],strict=True),1):
        state=item['status']
        result=validate(cpu,b['id'],i,src,n,state)
        key,clock=('hz',state['pl']['hz']) if cpu=='pl' else ('cache',state['cache'])
        if clock!=plan.setdefault(key,clock):
            raise ValueError('运行中修改了时钟或翻译缓存')
        if not 0<item['elapsed_s']<235:
            raise ValueError('客机往返时间无效')
        if n==11:
            if result['size']!=plan.setdefault('elf',result['size']):
                raise ValueError('同一份源码编译出的文件长度不一致')
            rows.append(dict(build_ms=result['build_ms'],run_ms=result['run_ms'],
                             total_ms=result['build_ms']+result['run_ms'],elapsed_s=item['elapsed_s']))
    if images:
        from PIL import Image,ImageChops
        with Image.open(folder/'queens11.png') as a,Image.open(folder/'queens8.png') as b:
            if a.width<640 or not ImageChops.difference(a,b).getbbox():
                raise ValueError('两次运行的画面没有更新')
    return dict(boot_s=run['boot_s'],first=rows[0],rest=rows[1:])


def med(rows):
    return {k:statistics.median(row[k] for row in rows) for k in rows[0]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--desk',default='z7lite:7010')
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('--repeat',type=int,choices=range(1,11),default=3)
    p.add_argument('--cpu',nargs='+',choices=ENGINES,default=list(ENGINES))
    p.add_argument('--identify',action='store_true')
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out',type=Path)
    mode.add_argument('--replay',type=Path)
    p.add_argument('--raw-only',action='store_true')
    a=p.parse_args()
    if len(set(a.cpu))!=len(a.cpu) or a.raw_only and not a.replay:
        p.error('核心重复或测量时跳过图片')
    root=a.out or a.replay
    if a.out:
        from check_resume import Desk
        c=Desk(a.desk)
        board=Board(a.board)
    plan=dict(repeat=a.repeat,cores=a.cpu,sessions=[])
    if a.identify and a.out:
        plan['before']=identify(board,['lab'])
    runs={cpu:[] for cpu in a.cpu}
    for i in range(a.repeat):
        for cpu in a.cpu[::(-1 if i%2 else 1)]:
            d=root/f'{cpu}-{i+1}'
            if a.out:
                exercise(c,cpu,d)
            runs[cpu].append(replay(d,cpu,plan,not a.raw_only))
    path=root/'plan.json'
    if a.out:
        if a.identify:
            plan['after']=identify(board,['lab'])
        path.write_text(json.dumps(plan,indent=2)+'\n')
    stored=json.loads(path.read_bytes())
    if any(stored[k]!=v for k,v in plan.items()) or a.identify and 'before' not in stored:
        raise ValueError('工作台计划与实际记录不同')
    check_files(stored,['lab'])
    summary={}
    for cpu,data in runs.items():
        summary[cpu]=dict(boot_s=statistics.median(x['boot_s'] for x in data),
                          first=med([x['first'] for x in data]),warm=med([r for x in data for r in x['rest']]))
    path=root/'summary.json'
    if a.out:
        path.write_text(json.dumps(summary,indent=2)+'\n')
    if json.loads(path.read_bytes())!=summary:
        raise ValueError('工作台汇总不一致')
    print(summary,'PASS')


if __name__=='__main__':
    main()
