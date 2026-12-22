#!/usr/bin/env python3
"""在同一台 Win95 上连续换景. 按键走 Go 的输入接口, 新画面和设备回执分别核对."""
import hashlib
import json
from pathlib import Path
import re
import time


def views():
    records=json.loads((Path(__file__).resolve().parents[1]/'sim/views.json').read_bytes())
    if [r['key'] for r in records]!=['Digit1','ArrowRight','Backspace','Digit2','Digit3','Home','Enter']:
        raise ValueError('参考图的顺序不符')
    return records


def check_zoom(im,x,y,ref):
    if im.size!=(1024,768) or not 0<=x<=384 or not 0<=y<=384:
        return False
    rgb=im.crop((x,y,x+640,y+384)).convert('RGB').tobytes()
    return hashlib.sha256(rgb).hexdigest()==ref['rgb']


def receipt(status,initial,cpu,ref):
    if (status['id']!=initial['id'] or not status['run'] or status['profile']['id']!=cpu+'-coop' or
            status['scores'][cpu]!=initial['scores'][cpu] or status['benchError']):
        raise ValueError('交互时客机退出, 切换了会话或改动了基准成绩')
    log=status['debug' if cpu=='pl' else 'e9']
    device='A9' if cpu=='pl' else 'PL'
    target='VIEW '+device+' '+' '.join(str(ref[k]) for k in ('left','top','step','steps'))+' '
    lines=[s for s in log.splitlines() if s.startswith('VIEW ')]
    if not lines:
        return None
    if lines[-1].endswith(' FAIL'):
        raise ValueError(lines[-1])
    m=re.fullmatch(target+r'(\d+) OK',lines[-1])
    if m and 0<int(m[1])<120000:
        return lines[-1]


def exercise(d,cpu,out,initial,x,y,image):
    folder=out/'views'
    folder.mkdir(exist_ok=True)
    for ref in views():
        key=ref['key']
        d.key(key)
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            s=d.ask('status')
            entry=receipt(s,initial,cpu,ref)
            if entry:
                break
            time.sleep(.2)
        else:
            raise TimeoutError(key+' 没收到换景回执')
        (folder/(key+'.json')).write_text(json.dumps(s,indent=2)+'\n')
        # 串口先报完成时, 最后一条图还可能在路上.
        deadline=time.monotonic()+10
        while True:
            frame=image(d)
            if check_zoom(frame,x,y,ref):
                break
            if time.monotonic()>=deadline:
                frame.save(folder/(key+'-bad.png'))
                raise ValueError(key+' 像素与参考图不符')
            time.sleep(.15)
        frame.save(folder/(key+'.png'))
        print(key,entry,flush=True)


def check(cpu,out,initial,x,y,raw_only):
    folder=out/'views'
    for ref in views():
        key=ref['key']
        s=json.loads((folder/(key+'.json')).read_bytes())
        if not receipt(s,initial,cpu,ref):
            raise ValueError(key+' 的起点, 步长, 迭代次数或来源不符')
        if not raw_only:
            from PIL import Image
            with Image.open(folder/(key+'.png')) as im:
                if not check_zoom(im,x,y,ref):
                    raise ValueError(key+' 的 640x384 组 RGB 不对')
