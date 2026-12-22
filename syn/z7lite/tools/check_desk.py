#!/usr/bin/env python3
"""通过网线检查 Go 管理台, 在两种处理器上实际输入命令, 核对客机返回的结果."""
import argparse
import json
import os
from pathlib import Path
import re
import statistics
import struct
import time

from compare_net import check_files, identify
from run import Board

ENGINES=('pl','tcg')
MODES=('linux','dos','bench','test','mandel','coop')
CHECK='2532515601 8388608 /tmp/ram'
TOKEN='Z7-Input-486'
LOG_CHECK='1746574646 17600 /tmp/web'
LOG_RESULT='512 262144 64'


def image(d):
    from PIL import Image
    for _ in range(24):
        raw=d.ask('frame')
        if raw:
            seq,w,h,x,y,xs,ys=struct.unpack_from('<I6H',raw)
            if not seq or (x,y,xs,ys)!=(0,0,w,h) or len(raw)!=16+w*h*4:
                raise ValueError('画面长度或尺寸不对')
            return Image.frombytes('RGB',(w,h),raw[16:],'raw','BGRX')
        time.sleep(.2)
    raise TimeoutError('没有传回画面')


def text(d,msg):
    for i in range(0,len(msg),8):
        d.ask('input',id=d.id,events=[dict(kind='text',code=msg[i:i+8])])


def await_serial(d,marker,limit):
    deadline=time.monotonic()+limit
    while time.monotonic()<deadline:
        s=d.ask('status')
        if s['id']!=d.id or not s['run']:
            raise RuntimeError(f"客机退出或切换了, {s.get('debug','')[-360:]}")
        if marker in s['serial']:
            return s
        time.sleep(.12)
    raise TimeoutError(f"等待 {marker} 超时, 收到 {s['serial'][-250:]}")


def shell(d,cmd,marker):
    # 命令发完才开始计时. 键盘输入速度不该算进应用耗时.
    text(d,cmd)
    t=time.monotonic()
    text(d,'\n')
    await_serial(d,marker,600)
    return round(time.monotonic()-t,6)


def logs(d):
    # 两种状态共 576 行. 输入文件先单独校验, 再让 486 执行同一段 awk.
    text(d,"yes '192.0.2.86 GET /guest/ 200 512' | head -n 512 >/tmp/web; "
           "yes '192.0.2.70 GET /old 404 23' | head -n 64 >>/tmp/web; "
           "cksum /tmp/web >&3\n")
    await_serial(d,LOG_CHECK,60)
    cmd="cat /proc/uptime >&3; awk '$4==200{n++;b+=$5} $4==404{e++} END{print n,b,e}' /tmp/web >&3; "
    return shell(d,cmd+"cat /proc/uptime >&3; echo PARSED >&3",'PARSED')


def exercise(d,engine,mode,out,with_logs=False,views=False):
    name=engine+'-'+mode
    start=time.monotonic()
    s=d.ask('boot',id=d.id,profile=name)
    if not s['run'] or s['id']==d.id or s['profile']['id']!=name:
        raise ValueError('没有启动新客机')
    d.id=s['id']
    if mode=='linux':
        await_serial(d,'load average:',420)
    elif mode in ('bench','test','mandel','coop'):
        deadline=time.monotonic()+(490 if mode!='bench' else 60)
        while time.monotonic()<deadline:
            r=d.ask('status')
            if not r['run'] or r['id']!=d.id or r.get('benchError'):
                raise RuntimeError(r.get('benchError') or '测试中途结束或客机换了')
            if engine in r.get('scores',{}):
                break
            time.sleep(.25 if mode!='bench' else .08)
        else:
            raise TimeoutError('管理台没有收到有效成绩')
        (out/'measured.json').write_text(json.dumps(r,indent=2,ensure_ascii=False)+'\n')
    else:
        time.sleep(5)
    t=time.monotonic()
    meta=dict(name=name)
    if mode!='dos':
        meta['report_s']=round(t-start,6)
    time.sleep(1)
    # 把输入前后的实屏保留下来. 从 shell 读串口回执, 避免把键盘回显当成执行结果.
    image(d).save(out/'boot.png')
    if mode=='linux':
        text(d,'exec 3>/dev/ttyS0; echo '+TOKEN+' >&3\n')
        await_serial(d,TOKEN,20)
        cmd='cat /proc/uptime >&3; dd if=/dev/zero of=/tmp/ram bs=4096 count=2048; '
        cmd+='cksum /tmp/ram >&3; cat /proc/uptime >&3; echo DONE >&3'
        meta['elapsed_s']=shell(d,cmd,'DONE')
        if with_logs:
            meta['logs_s']=logs(d)
        text(d,'echo '+TOKEN+'; ls -l /tmp/ram\n')
    elif mode=='dos':
        text(d,'echo '+TOKEN+'>C:\\Z7TEST.TXT\n')
        time.sleep(.6)
        text(d,'type C:\\Z7TEST.TXT\n')
        text(d,'type C:\\Z7TEST.TXT>COM1\n')
        await_serial(d,TOKEN,24)
    time.sleep(1)
    s=d.ask('status')
    if s['id']!=d.id:
        raise RuntimeError('读取状态时客机已经切换')
    meta['status']=s
    (out/'session.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False)+'\n')
    image(d).save(out/'result.png')
    if views:
        import check_views
        x,y=map(int,s['scores'][engine]['marks'][-2].split()[-2:])
        check_views.exercise(d,engine,out,s,x,y,image)
    return verify(out,with_logs,views=views)


def verify(out,with_logs=False,raw_only=False,views=False):
    meta=json.loads((out/'session.json').read_bytes())
    engine,mode=meta['name'].split('-')
    s=meta['status']
    if not s['id'] or not s['run'] or s['board']['arch']!='arm' or s['profile']['id']!=meta['name']:
        raise ValueError('管理台的运行目标不对')
    if engine not in ENGINES or mode not in MODES:
        raise ValueError('不支持的客机')
    serial=s['serial'].replace('\r','')
    vendor='GeniuneAO486' if engine=='pl' else 'GenuineIntel'
    if engine=='pl' and (s['pl']['pid']!=s['pid'] or not s['pl']['hp'] or not s['pl']['run']):
        raise ValueError('PL 进程或 HP0 状态不符')
    if mode not in ('dos','test','mandel','coop') and (vendor not in serial or not 0<meta['report_s']<420):
        raise ValueError('处理器或启动时间不符')
    if mode=='linux':
        if 'Linux z7lite ' not in serial or 'i486' not in serial:
            raise ValueError('Linux 启动信息不符')
        clock=r'(\d+\.\d+) \d+\.\d+'
        found=re.search(r'(?m)^'+TOKEN+'\n'+clock+'\n'+CHECK+'\n'+clock+'\nDONE$',serial)
        if not found:
            raise ValueError('串口中没有完整的 8 MiB 校验结果')
        elapsed=meta['elapsed_s']
        guest=float(found[2])-float(found[1])
        if not 0<elapsed<600 or abs(guest-elapsed)>max(.7,elapsed*.15):
            raise ValueError(f'ARM 客机和主机计时不一致, {guest} 和 {elapsed}')
        meta['guest_s']=round(guest,3)
        if with_logs or 'logs_s' in meta:
            m=re.search(r'(?m)^DONE\n'+re.escape(LOG_CHECK)+'\n'+clock+'\n'+LOG_RESULT+'\n'+clock+'\nPARSED$',serial)
            if not m:
                raise ValueError('缺少日志文件校验或 awk 统计结果')
            wall=meta['logs_s']
            guest=float(m[2])-float(m[1])
            if not 0<wall<600 or abs(guest-wall)>max(.7,wall*.15):
                raise ValueError(f'处理日志时客机和主机计时不一致, {guest} 和 {wall}')
            meta['logs_guest_s']=round(guest,3)
    elif mode=='dos':
        if TOKEN not in serial.splitlines():
            raise ValueError('DOS 磁盘上的文件没从 COM1 读回来')
    elif mode=='bench' and ('BENCH PASS' not in serial or 'BENCH FAIL' in serial):
        raise ValueError('基准测试失败')
    if mode in ('test','mandel','coop') or (mode=='bench' and 'scores' in s):
        score=s['scores'][engine]
        measured=json.loads((out/'measured.json').read_bytes())
        if (score['cpu']!=engine or score['vendor']!=vendor or score['id']!=s['id'] or
                measured['id']!=s['id'] or measured['scores']!=s['scores'] or s['benchError'] or
                not 0<score['boot_ms']<score['total_ms']<=meta['report_s']*1000+100):
            raise ValueError('成绩与本轮会话或计时不符')
        if mode in ('mandel','coop'):
            from check_mandel import progress,verify_unit
            raw=measured['e9' if engine=='tcg' else 'debug']
            tail=[line for line in raw.splitlines() if line.startswith(('RACE ','COOP '))]
            # 日志只返回末尾. 完整记录随这一轮的分数保存, 能看到的部分两边得对上.
            marks=score.get('marks',tail)
            if (not tail or marks[-len(tail):]!=tail or
                    any(not line.startswith(('RACE ','COOP ')) for line in marks)):
                raise ValueError('分形成绩和本轮原始日志不符')
            verify_unit('\n'.join(marks),engine,mode=='coop')
            lines=[line for line in marks if line.startswith('RACE ')]
            if len(lines)<2:
                raise ValueError('没有看到渲染进度')
            x,y,ticks=progress(lines,vendor,lines[-2])
            if ticks[5::6]!=score['items_ms']:
                raise ValueError('渲染进度与管理台不符')
            meta['draw_s']=ticks[-1]/1000
        elif mode=='test':
            report=measured['e9' if engine=='tcg' else 'debug']
            row=re.search(r'RACE DATA '+vendor+r' 1111 4 1[23]\d{4} 1024 768 32 (\d+) (\d+) (\d+) (\d+) 1111',report)
            if not row or 'RACE PASS' not in report or list(map(int,row.groups()))!=score['items_ms']:
                raise ValueError('Win95 成绩与 E9 不符')
        else:
            rows=re.findall(r'(?m)^RUN (\d+) +([ 0-9]+)$',serial)
            if [x[0] for x in rows]!=list('12345'):
                raise ValueError('缺少串口计时')
            samples=[list(map(int,x[1].split())) for x in rows]
            items=[statistics.median(col)*1000/1193182 for col in zip(*samples)]
            if items!=score['items_ms'] or len(items)!=5:
                raise ValueError('PIT 分项时间与管理台不符')
        meta['boot_s']=score['boot_ms']/1000
        meta['total_s']=score['total_ms']/1000
    if views:
        import check_views
        if mode!='coop':
            raise ValueError('只有协同模式才能换景')
        check_views.check(engine,out,s,x,y,raw_only)
    if raw_only:
        return {k:v for k,v in meta.items() if k!='status'}
    from PIL import Image,ImageChops
    with Image.open(out/'boot.png') as a,Image.open(out/'result.png') as b:
        # 真彩色会用掉超过 65536 种颜色, 这里看各通道有没有变化就够了.
        if a.size!=b.size or a.width<600 or a.height<320 or not any(lo!=hi for lo,hi in b.convert('RGB').getextrema()):
            raise ValueError('实屏异常')
        if mode=='test':
            from check_race import colors
            colors(b)
        if mode in ('mandel','coop'):
            from check_mandel import check_pixels
            check_pixels(b.convert('RGB').tobytes(),x,y)
        if mode not in ('bench','test','mandel','coop') and not ImageChops.difference(a,b).getbbox():
            raise ValueError('输入后画面没变')
    return {k:v for k,v in meta.items() if k!='status'}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--desk',default='z7lite:7010',metavar='HOST:PORT')
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--out',type=Path,help='在线检查, 会重新启动客机')
    group.add_argument('--replay',type=Path,help='离线核对已有结果')
    p.add_argument('--mode',nargs='+',choices=MODES,default=MODES[:3])
    p.add_argument('--board',default=os.environ.get('Z7_BOARD','root@z7lite'))
    p.add_argument('--identify',action='store_true',help='用 SSH 记录测试前后的程序和镜像摘要')
    p.add_argument('--logs',action='store_true',help='Linux 多测一轮 BusyBox awk 日志统计')
    p.add_argument('--views',action='store_true',help='协同模式交卷后切换七个视口并逐像素核对')
    p.add_argument('--cpu',nargs='+',choices=ENGINES,default=ENGINES)
    p.add_argument('--repeat',type=int,choices=range(1,11),default=1)
    p.add_argument('--raw-only',action='store_true',help='离线核对会话, 计时, 串口和 E9, 不打开 PNG')
    a=p.parse_args()
    if a.raw_only and not a.replay:
        p.error('--raw-only 需要 --replay')
    if len(set(a.mode))!=len(a.mode) or len(set(a.cpu))!=len(a.cpu) or (a.logs and 'linux' not in a.mode):
        p.error('处理器和模式不能重复, --logs 需要 linux')
    if a.views and 'coop' not in a.mode:
        p.error('--views 需要 coop')
    d=None
    if a.out:
        from check_resume import Desk
        d=Desk(a.desk)
    path=(a.out or a.replay)/'plan.json'
    plan=dict(modes=a.mode,repeat=a.repeat,cores=a.cpu,logs=a.logs,sessions=[])
    if a.views:
        plan['views']=True
    if d and a.identify:
        board=Board(a.board)
        plan['before']=identify(board,a.mode)
    rows=[]
    for i in range(a.repeat):
        for mode in a.mode:
            for cpu in a.cpu[::(-1 if i%2 else 1)]:
                folder=(a.out or a.replay)/f'{cpu}-{mode}-{i+1}'
                if d:
                    folder.mkdir(exist_ok=True,parents=True)
                    try:
                        row=exercise(d,cpu,mode,folder,a.logs,a.views and mode=='coop')
                    except Exception:
                        (folder/'error.json').write_text(json.dumps(d.ask('status'),indent=2))
                        image(d).save(folder/'error.png')
                        raise
                else:
                    row=verify(folder,a.logs,a.raw_only,a.views and mode=='coop')
                state=json.loads((folder/'session.json').read_bytes())['status']
                if row['name']!=f'{cpu}-{mode}' or state['id'] in plan['sessions']:
                    raise ValueError(f'{folder} 的客机身份不对或重复了')
                plan['sessions'].append(state['id'])
                print(row,'PASS',flush=True)
                rows.append(row)
    if d:
        if a.identify:
            plan['after']=identify(board,a.mode)
        path.write_text(json.dumps(plan,indent=2)+'\n')
    elif path.exists() or a.identify:
        record=json.loads(path.read_bytes())
        if any(record[k]!=v for k,v in plan.items()):
            raise ValueError('保存的会话或轮次与复测要求不同')
        plan=record
    if a.identify and not plan.get('before'):
        raise ValueError('缺少实板程序摘要')
    check_files(plan,a.mode)
    for name in sorted({r['name'] for r in rows}):
        values=[r for r in rows if r['name']==name]
        print(name,len(values),'轮通过', {k:round(statistics.median(r[k] for r in values),3)
            for k in values[0] if k.endswith('_s')})


if __name__=='__main__':
    main()
