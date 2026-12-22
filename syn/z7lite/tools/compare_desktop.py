#!/usr/bin/env python3
"""从管理台实际收取的增量画面测 Win95 冷启动和键鼠响应. 每次切换都重新开机."""
import argparse
import json
import os
from pathlib import Path
import statistics
import struct
import time

from PIL import Image, ImageChops
from check_resume import Desk, changed
from compare_net import check_files,identify
from run import Board

DESKTOP=(1024,768)
CENTER=(260,185,820,585)


def update(img, seq, data):
    if len(data)<16:
        raise ValueError('缺少增量画面')
    current,w,h=struct.unpack_from('<IHH',data)
    if not current or current==seq or not (0<w<=2048 and 0<h<=1536):
        raise ValueError('帧号或分辨率不对')
    whole=img is None or img.size!=(w,h)
    if whole:
        img=Image.new('RGB',(w,h))
    off=8
    while off<len(data):
        if off+8>len(data):
            raise ValueError('矩形头不完整')
        x,y,a,b=struct.unpack_from('<4H',data,off)
        off+=8
        if not a or not b or x+a>w or y+b>h or (whole and (x,y,a,b)!=(0,0,w,h)):
            raise ValueError('增量更新越界或没有首帧')
        end=off+a*b*4
        if end>len(data):
            raise ValueError('缺少像素')
        img.paste(Image.frombytes('RGB',(a,b),data[off:end],'raw','BGRX'),(x,y))
        off=end
    return img,current


def taskbar(img):
    if img.size!=DESKTOP:
        return False
    bar=img.crop((300,750,650,765))
    return list(bar.getdata()).count((192,192,192))>=2600


def moved(a,b):
    d=ImageChops.difference(a.crop(CENTER),b.crop(CENTER)).convert('L')
    return sum(d.histogram()[36:])


class Screen:
    def __init__(self,c):
        self.desk=c
        self.image=None
        self.seq=self.size=self.packets=0

    def wait(self,accept,limit,minimum=0):
        # 和页面一样, 传最后接收的帧号, 不为量几百个像素的改变反复拉整屏.
        start=time.monotonic()
        while time.monotonic()-start<limit:
            raw=self.desk.ask(f'frame?wait=1&id={self.desk.id}&after={self.seq}')
            if raw:
                self.size+=len(raw)
                self.packets+=1
                self.image,self.seq=update(self.image,self.seq,raw)
            if self.image and time.monotonic()-start>=minimum and accept(self.image):
                return time.monotonic()
            time.sleep(.004)
        raise TimeoutError('没有看到预期的 Win95 画面')


def measure(c,cpu,group,d):
    if c.ask('status')['run']:
        c.ask('boot',profile='stop',id=c.id)
    start=time.monotonic()
    result=c.ask('boot',profile=cpu+'-windows',id=c.id)
    if not result['run'] or result['id']==c.id or result['profile']['id']!=cpu+'-windows':
        raise RuntimeError('没有切到目标客机')
    c.id=result['id']
    display=Screen(c)
    begin=display.wait(taskbar,420)
    row=dict(cpu=cpu,id=c.id,boot_s=round(begin-start,6),steps=[])
    print(d.name,'任务栏',row['boot_s'],'秒',flush=True)
    # 两边都让启动组跑完. PL 外设线程持续轮询, 不能靠 A9 空闲率判断.
    display.wait(taskbar,45,18)
    before=c.ask('status')
    base=display.image.copy()
    images={'base':base}
    try:
        for i in range(group):
            for event in ('open','close','move'):
                last=display.image.copy()
                q,offset=display.seq,display.size
                t=time.monotonic()
                if event=='move':
                    c.ask('input',id=c.id,events=[dict(kind='mouse',x=26 if i%2==0 else -26,y=0,buttons=0)])
                    cond=lambda img: moved(last,img)>=55
                elif event=='open':
                    c.key('MetaLeft')
                    cond=lambda img: changed(base,img)>=24000
                else:
                    c.key('Escape')
                    cond=lambda img: changed(base,img)<1200
                seen=display.wait(lambda img: display.seq!=q and taskbar(img) and cond(img),36)
                name=f'{i+1}-{event}'
                images[name]=display.image.copy()
                step=dict(event=event,seq=display.seq,ms=round((seen-t)*1000,3),bytes=display.size-offset)
                row['steps'].append(step)
                print(d.name,name,step['ms'],'ms',step['bytes'],'B',flush=True)
                display.wait(taskbar,6,.45)
        after=c.ask('status')
        row.update(before=before,after=after,bytes=display.size,packets=display.packets)
        (d/'run.json').write_text(json.dumps(row,indent=2,ensure_ascii=False)+'\n')
    finally:
        images['last']=display.image
        for name,img in images.items():
            img.save(d/(name+'.png'))


def rounds(plan):
    for i in range(plan['repeat']):
        for cpu in plan['cores'][::(-1 if i%2 else 1)]:
            yield cpu,f'{i+1}-{cpu}'


def verify(d):
    plan=json.loads((d/'plan.json').read_bytes())
    if (not 1<=plan['repeat']<=10 or not 2<=plan['samples']<=15 or not plan['cores']
            or not set(plan['cores'])<={'pl','tcg'} or len(set(plan['cores']))!=len(plan['cores'])):
        raise ValueError('组数或处理器不对')
    scores={}
    sessions=set()
    disks=set()
    for cpu,name in rounds(plan):
        folder=d/name
        r=json.loads((folder/'run.json').read_bytes())
        if (r['cpu']!=cpu or r['id'] in sessions or not 0<r['boot_s']<450 or
                len(r['steps'])!=plan['samples']*3 or r['packets']<=len(r['steps'])):
            raise ValueError('会话, 硬件或次数不对')
        sessions.add(r['id'])
        a,b=r['before'],r['after']
        for s in (a,b):
            disks.add(s['profile']['disk'])
            if (not s['run'] or s['id']!=r['id'] or s['pid']!=a['pid'] or
                    s['profile']['id']!=cpu+'-windows' or s['profile']['memory']!=128 or
                    s['board']['arch']!='arm' or (s['width'],s['height'])!=DESKTOP):
                raise ValueError('测试中客机改变或没有在板上执行')
            if cpu=='pl' and not (s['pl']['hp'] and s['pl']['vbe_hp'] and s['pl']['bpp']==32):
                raise ValueError('PL 未启用真彩色直连显存')
        def load(key):
            with Image.open(folder/(key+'.png')) as f:
                im=f.convert('RGB')
            if not taskbar(im):
                raise ValueError('没有任务栏')
            return im
        base=last=load('base')
        g=scores.setdefault(cpu,{})
        g.setdefault('boot_s',[]).append(r['boot_s'])
        for j,step in enumerate(r['steps']):
            i,k=divmod(j,3)
            key=('open','close','move')[k]
            im=load(f'{i+1}-{key}')
            if (step['event']!=key or not 0<step['ms']<38000 or step['bytes']<20 or not step['seq'] or
                    (j and step['seq']<=r['steps'][j-1]['seq']) or
                    (k==0 and changed(base,im)<24000) or (k==1 and changed(base,im)>=1200) or
                    (k==2 and not 55<=moved(last,im)<=4000)):
                raise ValueError(f'{name} 第 {i+1} 轮 {key} 的帧或时间不对')
            g.setdefault(('first_' if not i else '')+key+'_ms',[]).append(step['ms'])
            last=im
        if 'ticks' in a['board']:
            for k in (0,1):
                dt=b['board']['ticks'][k]-a['board']['ticks'][k]
                idle=b['board']['idle'][k]-a['board']['idle'][k]
                if dt<=0 or not 0<=idle<=dt:
                    raise ValueError('A9 计数异常')
                g.setdefault(f'cpu{k}_busy_pct',[]).append(100*(dt-idle)/dt)
            g.setdefault('free_mib',[]).append(b['board']['availableKiB']/1024)
            g.setdefault('move_bytes',[]).extend(x['bytes'] for x in r['steps'] if x['event']=='move')
        if cpu=='pl' and 'vbe_frames' in a['pl']:
            frames,part,n=[b['pl'][k]-a['pl'][k] for k in ('vbe_frames','vbe_partial','vbe_bytes')]
            if not (0<=part<=frames and 0<n<=frames*1024*768*4):
                raise ValueError('显存读量异常')
            g.setdefault('vbe_read_pct',[]).append(100*n/(frames*1024*768*4))
    if len(disks)!=1:
        raise ValueError('两种核心使用的盘名不一致')
    check_files(plan,[],disks.pop())
    return {c:{k:round(statistics.median(values),3) for k,values in s.items()} for c,s in scores.items()}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--desk',default='z7lite:7010',metavar='HOST:PORT')
    p.add_argument('--board',default=os.environ.get('Z7_BOARD','root@z7lite'))
    p.add_argument('--identify',action='store_true',help='对照前后用 SSH 核对位流, 程序, 显卡 ROM 和桌面盘')
    p.add_argument('--cores',nargs='+',choices=('pl','tcg'),default=['pl','tcg'])
    p.add_argument('--repeat',type=int,choices=range(1,11),default=1)
    p.add_argument('--samples',type=int,choices=range(2,16),default=6)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--replay',action='store_true')
    a=p.parse_args()
    if not a.replay:
        c=Desk(a.desk)
        plan=dict(repeat=a.repeat,samples=a.samples,cores=a.cores)
        if a.identify:
            board=Board(a.board)
            images={p['disk'] for p in c.ask('profiles') if p['mode']=='windows' and p['cpu'] in a.cores}
            if len(images)!=1:
                p.error('管理台上的桌面盘不唯一')
            disk=images.pop()
            plan['before']=identify(board,[],disk)
        a.out.mkdir(exist_ok=True,parents=True)
        (a.out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
        for cpu,name in rounds(plan):
            d=a.out/name
            d.mkdir()
            measure(c,cpu,a.samples,d)
        if a.identify:
            plan['after']=identify(board,[],disk)
            (a.out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    summary=verify(a.out)
    path=a.out/'summary.json'
    if not a.replay:
        path.write_text(json.dumps(summary,indent=2)+'\n')
    elif json.loads(path.read_bytes())!=summary:
        raise ValueError('汇总与逐帧结果不符')
    print(json.dumps(summary,indent=2))
