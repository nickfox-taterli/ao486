#!/usr/bin/env python3
"""从局域网检查 Win95 桌面快照. 连续恢复, 取回整帧, 用键盘打开和关闭开始菜单."""
import argparse
import json
from pathlib import Path
import statistics
import struct
import time
import urllib.request

from PIL import Image, ImageChops


class Desk:
    def __init__(self, host):
        self.url='http://'+host+'/api/'
        self.client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.id=self.ask('status')['id']

    def ask(self, path, **data):
        body=json.dumps(data).encode() if data else None
        req=urllib.request.Request(self.url+path, data=body,headers={'Content-Type':'application/json'})
        with self.client.open(req,timeout=175) as r:
            raw=r.read()
            if path.startswith('frame'):
                if raw and r.headers['X-Session']!=str(self.id):
                    raise ValueError('客机在截图时发生了切换')
                return raw
            if raw:
                return json.loads(raw)

    def key(self,*keys):
        self.ask('input',id=self.id,events=[dict(kind='combo',code=' '.join(keys))])

    def desktop(self,timeout=18):
        # 每次都要求整帧, 免得只量到一块增量数据的传输时间.
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            raw=self.ask('frame')
            if raw:
                seq,w,h,x,y,rw,rh=struct.unpack_from('<I6H',raw)
                if (w,h)==(1024,768):
                    if not seq or (x,y,rw,rh)!=(0,0,w,h) or len(raw)!=16+w*h*4:
                        raise ValueError('整帧长度或尺寸不符')
                    img=Image.frombytes('RGB',(w,h),raw[16:],'raw','BGRX')
                    # 壁纸会比资源管理器先出现, 在默认配色下等到底部任务栏就绪.
                    bar=img.crop((300,750,650,765))
                    if list(bar.getdata()).count((192,192,192))>=2600:
                        return img
            if not self.ask('status')['run']:
                raise ValueError('客机意外退出')
            time.sleep(.1)
        raise TimeoutError('没看到 1024x768 桌面')


def changed(a,b):
    # 取开始菜单区域, 避开时钟. 考虑到鼠标闪动和任务栏更新, 按变动像素数量判断.
    rect=(0,350,230,735)
    diff=ImageChops.difference(a.crop(rect),b.crop(rect)).convert('L')
    return sum(diff.histogram()[12:])


def interact(c,out,name):
    first=c.desktop()
    for opening in (True,False):
        c.key(*(('MetaLeft',) if opening else ('Escape',)))
        until=time.monotonic()+(28 if name=='cold' else 12)
        while time.monotonic()<until:
            time.sleep(.35)
            now=c.desktop()
            n=changed(first,now)
            if opening and n>=24000:
                opened=time.monotonic()
                menu=now
                break
            if not opening and n<1200:
                break
        else:
            now.save(out/(name+'-error.png'))
            raise ValueError(f'开始菜单没能正常{"打开" if opening else "关闭"}, 差异 {n} 像素')
    first.save(out/(name+'.png'))
    menu.save(out/(name+'-menu.png'))
    now.save(out/(name+'-closed.png'))
    return opened


def settle(c):
    # 任务栏刚出来时, 驱动和启动组还在占用 A9. 等它连着几秒空下来再操作.
    since=time.monotonic()
    quiet=since
    while True:
        s=c.ask('status')
        t=time.monotonic()
        if not s['run'] or s['id']!=c.id:
            raise ValueError('等桌面时换了客机')
        if s['board']['load'][1]>=60:
            quiet=t
        if t-quiet>=3 or t-since>=35:
            return round(t-since,3)
        time.sleep(.6)


def test(a):
    c=Desk(a.desk)
    d=a.out
    d.mkdir(parents=True,exist_ok=True)
    runs=[]
    record={'runs':runs}
    if a.save:
        s=c.ask('status')
        if not s['run'] or not s['profile'].get('canSave'):
            raise ValueError('请先用支持快照的 TCG 启动 Windows 95')
        c.desktop(timeout=420)
        record['settle_s']=settle(c)
        interact(c,d,'cold')
        record['close_s']=settle(c)
        t=time.monotonic()
        s=c.ask('snapshot',id=c.id)
        if s['run'] or s['id']!=c.id:
            raise ValueError('没能保存并结束当前会话')
        record['save_s']=round(time.monotonic()-t,6)
        print('快照写入完成, %.3f 秒'%record['save_s'],flush=True)
    for i in range(a.repeat):
        t=time.monotonic()
        s=c.ask('boot',profile='tcg-resume',id=c.id)
        if not s['run'] or s['id']==c.id or s['profile']['id']!='tcg-resume':
            raise ValueError('没有进入新的恢复会话')
        c.id=s['id']
        boot=time.monotonic()-t
        picture=c.desktop()
        frame=time.monotonic()-t
        name=f'warm-{i+1}'
        picture.save(d/(name+'-first.png'))
        opened=interact(c,d,name)-t
        runs.append(dict(id=c.id,boot_s=round(boot,6),frame_s=round(frame,6),menu_s=round(opened,6)))
        print(f'第 {i+1} 次, CPU 就绪 {boot:.3f} 秒, 取回完整桌面 {frame:.3f} 秒, 菜单 {opened:.3f} 秒, 键盘通过',flush=True)
    (d/'resume.json').write_text(json.dumps(record,indent=2)+'\n')


def check(d):
    result=json.loads((d/'resume.json').read_bytes())
    runs=result['runs']
    if not runs or len(set(r['id'] for r in runs))!=len(runs):
        raise ValueError('缺少独立会话')
    names=[]
    if 'save_s' in result:
        if not 0<result['save_s']<175:
            raise ValueError('保存时间异常')
        names.append('cold')
    for i,r in enumerate(runs):
        if not 0<r['boot_s']<=r['frame_s']<=r['menu_s']<60:
            raise ValueError('恢复时间异常')
        names.append(f'warm-{i+1}')
    first=None
    for name in names:
        def load(suffix=''):
            with Image.open(d/(name+suffix+'.png')) as im:
                if im.size!=(1024,768):
                    raise ValueError('画面尺寸不符')
                return im.convert('RGB')
        img=load()
        if first is None:
            first=img
        if changed(img,load('-menu'))<24000 or changed(img,load('-closed'))>=1200:
            raise ValueError(f'{name} 键盘交互结果不符')
        if changed(first,img)>1200 or (name!='cold' and changed(first,load('-first'))>1200):
            raise ValueError(f'{name} 恢复出来的桌面和原始画面不符')
    print('共 %d 次恢复, 就绪中位数 %.3f 秒, 完整画面中位数 %.3f 秒, 菜单中位数 %.3f 秒, 交互通过'%(
          len(runs),statistics.median(r['boot_s'] for r in runs),statistics.median(r['frame_s'] for r in runs),
          statistics.median(r['menu_s'] for r in runs)))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--desk',default='z7lite:7010',metavar='HOST:PORT')
    p.add_argument('--save',action='store_true',help='先把当前的 Win95 桌面保存为新快照')
    p.add_argument('--repeat',type=int,choices=range(1,11),default=3)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out',type=Path,help='在线测试会结束当前会话, 在新目录保存结果')
    mode.add_argument('--replay',type=Path,help='只复核保存的画面和记录')
    a=p.parse_args()
    if a.out:
        test(a)
    check(a.replay or a.out)
