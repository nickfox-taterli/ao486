#!/usr/bin/env python3
"""从 Win95 原始画面和 E9 进度独立复查每一条, 无需 Windows 盘."""
import argparse
import hashlib
import json
import lzma
from pathlib import Path
import re

from check_race import raw_rgb
from race_board import DRAW_MARKS, ROW_MARKS

# 主机用 sim/mandel.py 的整数除法逐像素得到, 也和单独编译的 C 版本对过.
REFERENCE=json.loads((Path(__file__).resolve().parents[1]/'desk/mandel.json').read_bytes())
STEPS=REFERENCE['steps']
RGB=REFERENCE['rgb']


def check_pixels(rgb,x,y):
    if len(rgb)!=1024*768*3 or not (0<=x<=1024-640 and 0<=y<=768-384):
        raise ValueError('分形窗口不在画面内')
    image=hashlib.sha256()
    for i in range(384):
        p=((y+i)*1024+x)*3
        image.update(rgb[p:p+640*3])
    if image.hexdigest()!=RGB:
        raise ValueError('渲染结果的 640x384 组 RGB 与主机参考图不符')


def progress(lines,vendor,report):
    if (len(lines)!=len(DRAW_MARKS) or lines[:2]!=['RACE START','RACE DRAW'] or
            lines[-2:]!=[report,'RACE PASS']):
        raise ValueError('没收到完整的 E9 渲染报告')
    m=re.fullmatch(r'RACE DATA (\w+) 1111 4 (\d+) 1024 768 (\d+) (\d+)',report)
    if not m or m[1]!=vendor or not 129000<=int(m[2])<131072:
        raise ValueError('处理器, 内存, Windows 版本或分辨率不符')
    x,y=int(m[3]),int(m[4])
    ticks=[]
    for name,step,line in zip(ROW_MARKS,STEPS,lines[2:-2],strict=True):
        m=re.fullmatch(rf'RACE {name} {step} (\d+)',line)
        if not m or (ticks and int(m[1])<ticks[-1]):
            raise ValueError(f'进度, 累计步数或时钟不对, {line}')
        ticks.append(int(m[1]))
    return x,y,ticks


def verify_unit(raw,cpu,coop):
    evidence=[s for s in raw.splitlines() if s.startswith('COOP ')]
    source={'pl':'A9','tcg':'PL'}[cpu]
    if evidence!=([f'COOP {source} 384 245760'] if coop else []):
        raise ValueError('渲染模式, 协同计算来源或点数不符')


def check(folder,raw_only=False,coop=False):
    data=json.loads((folder/'race.json').read_bytes())
    cpu,t=data['cpu'],data['times']
    vendor={'pl':'GeniuneAO486','tcg':'GenuineIntel'}[cpu]
    if list(t)!=DRAW_MARKS or not 0<t['START']<t['DRAW']<t['ROW384']<=t['PASS']<480:
        raise ValueError('渲染进度不全或时间顺序不符')
    raw=(folder/'race.log').read_text(errors='replace')
    verify_unit(raw,cpu,coop)
    lines=[s for s in raw.splitlines() if s.startswith('RACE ')]
    x,y,ticks=progress(lines,vendor,data['report'])
    if cpu=='pl':
        st=data['status']
        if not (st['hp'] and st['vbe'] and st['ram']==128 and st['bpp']==32 and
                st['width']==1024 and st['height']==768 and
                bool(st.get('vbe_hp'))==('--vbe-hp' in data['cmd']) and
                (not st.get('vbe_hp') or st['video_maps'])):
            raise ValueError('PL 实机内存或显存模式不符')
    if any(t[b]<t[a] for a,b in zip(DRAW_MARKS,DRAW_MARKS[1:])):
        raise ValueError('E9 计时倒退')
    # 主机按 ARM 读到整行的时刻计时. 比较累计用时, 相邻两行在一次读取里出现时也能复查.
    for name,tick in zip(ROW_MARKS,ticks,strict=True):
        elapsed=(t[name]-t['DRAW'])*1000
        if abs(elapsed-tick)>max(120,elapsed*.1):
            raise ValueError(f'{name} 的时钟不符, ARM 累计 {elapsed:.1f} ms, 客机 {tick} ms')
    pixels=raw_rgb(cpu,lzma.decompress((folder/'original.xz').read_bytes()),1024,768)
    check_pixels(pixels,x,y)
    if not raw_only:
        from PIL import Image
        with Image.open(folder/'frame.png') as image:
            if image.size!=(1024,768) or pixels!=image.convert('RGB').tobytes():
                raise ValueError('管理机保存的 PNG 与原始显存不一致')
    return dict(cpu=cpu,vendor=vendor,boot_s=t['START'],ready_s=t['ROW384'],
                draw_s=round(t['ROW384']-t['DRAW'],6),guest_ms=ticks[-1],box=[x,y,640,384],
                rows_s=[t['DRAW']]+[t[key] for key in ROW_MARKS])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path,nargs='+')
    p.add_argument('--raw-only',action='store_true')
    p.add_argument('--coop',action='store_true')
    a=p.parse_args()
    for folder in a.folder:
        print(folder,json.dumps(check(folder,a.raw_only,a.coop)))
