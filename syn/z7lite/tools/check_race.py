#!/usr/bin/env python3
"""从 E9 标记重算 Win95 用时, 并独立核对客机窗口里的所有颜色."""
import argparse
import json
import io
import lzma
from pathlib import Path
import re
import struct

from race_board import MARKS

STAGES = ('ALU','MEMORY','DISK','RGB')


def colors(image):
    return rgb_rows(image.convert('RGB').tobytes(),image.width)


def rgb_rows(pixels,width):
    # 用第一行定位图案, 别依赖窗口标题栏厚度或配色方案.
    width *= 3
    first = bytes(c for x in range(512) for c in (x>>1,0,x&255))
    offset = pixels.find(first)
    if offset < 0 or offset%3 or offset%width+len(first)>width:
        raise ValueError('没有找到完整的 RGB 测试条')
    for y in range(128):
        index = offset+y*width
        row = bytes(c for x in range(512) for c in (x>>1,2*y,(x^(y*3))&255))
        if pixels[index:index+len(row)] != row:
            raise ValueError(f'第 {y+1} 行像素不同, 请检查鼠标遮挡或色深')
    return [offset%width//3,offset//width,512,128]


def raw_rgb(cpu,raw,w,h):
    # 发布包里 PL 给的是 VBE1 原始帧, QEMU 给的是 P6. 独立核对时不用先还原 PNG.
    if cpu=='pl':
        if raw[:16]!=struct.pack('<4sIII',b'VBE1',w,h,32) or len(raw)!=16+w*h*4:
            raise ValueError('原始显存头或 BGRX 字节数不对')
        pixels=bytearray(w*h*3)
        for i in range(3):
            pixels[i::3]=raw[18-i::4]
        return pixels
    head=f'P6\n{w} {h}\n255\n'.encode('ascii')
    if cpu!='tcg' or not raw.startswith(head) or len(raw)!=len(head)+w*h*3:
        raise ValueError('原始 PPM 头或 RGB 字节数不对')
    return raw[len(head):]


def render(cpu,raw):
    from PIL import Image
    if cpu=='pl':
        import frame
        return frame.render(raw).convert('RGB')
    with Image.open(io.BytesIO(raw),formats=['PPM']) as ppm:
        return ppm.convert('RGB')


def check(folder,raw_only=False):
    run = json.loads((folder/'race.json').read_bytes())
    cpu, times = run['cpu'], run['times']
    expect = {'tcg':'GenuineIntel','pl':'GeniuneAO486'}[cpu]
    if list(times)!=MARKS or not all(0<times[a]<times[b]<480 for a,b in zip(MARKS,MARKS[1:])):
        raise ValueError('计时标记缺失或顺序错误')
    if run['cmd'][:3] != ['taskset','-c','1']:
        raise ValueError('客机没有固定到第二核')
    match = re.fullmatch(r'RACE DATA (\w+) 1111 4 (\d+) (\d+) (\d+) 32 (\d+) (\d+) (\d+) (\d+) 1111',run['report'])
    if not match or match[1]!=expect:
        raise ValueError('Win95 版本, 处理器, 色深或校验结果不同')
    ram,width,height,*ticks=map(int,match.groups()[1:])
    if not 129000<=ram<131072 or (width,height)!=(1024,768):
        raise ValueError('对照组需要 128 MiB 和 1024x768')
    lines = [line for line in (folder/'race.log').read_text(errors='replace').splitlines()
             if line.startswith('RACE ')]
    if lines != [run['report'] if n=='DATA' else 'RACE '+n for n in MARKS]:
        raise ValueError('E9 原文不一致')
    if cpu=='pl':
        st=run['status']
        if not (st['hp'] and st['vbe'] and st['ram']==128 and st['bpp']==32 and
                st['width']==width and st['height']==height and st['ide_write']>1024):
            raise ValueError('PL 实机计数或显存模式不一致')
        if ('--vbe-hp' in run['cmd'])!=bool(st.get('vbe_hp')) or (st.get('vbe_hp') and not st['video_maps']):
            raise ValueError('显存直连选项与计数不符')
    wall = [round((times[b]-times[a])*1000,2) for a,b in zip(STAGES,STAGES[1:]+('END',))]
    if any(abs(x-y)>max(120,x*.1) for x,y in zip(wall,ticks)):
        raise ValueError(f'客机时钟 {ticks} 和 ARM 时钟 {wall} 差异太大')
    original=folder/'original.xz'
    pixels=None
    if raw_only or original.is_file():
        pixels=raw_rgb(cpu,lzma.decompress(original.read_bytes()),width,height)
        box=rgb_rows(pixels,width)
    if not raw_only:
        from PIL import Image
        with Image.open(folder/'frame.png') as image:
            if image.size!=(width,height):
                raise ValueError('截图分辨率错误')
            if pixels is not None and pixels!=image.convert('RGB').tobytes():
                raise ValueError('原始显存与截图不一致')
            box=colors(image)
    return dict(cpu=cpu,vendor=expect,boot_s=times['START'],ready_s=times['PASS'],
                ms=dict(zip(STAGES,wall)),guest_ms=dict(zip(STAGES,ticks)),rgb=box)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path,nargs='+')
    for folder in parser.parse_args().folder:
        report=check(folder)
        print(json.dumps(report), '65536 个像素和计时全部通过')


if __name__=='__main__':
    main()
