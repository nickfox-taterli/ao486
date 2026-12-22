#!/usr/bin/env python3
"""复查压缩盘 Win95 连续运行时的计数, 计算器剪贴板存盘和复用后的记录."""
import argparse
import json
from pathlib import Path
import re
import struct

from check_packed_runs import load
from firmware import FD_BASE


def status(root,name,hz):
    text=(root/(name+'.log')).read_text()
    if f'CPU {hz} Hz  控制 2033  内存 32 MiB' not in text:
        raise ValueError('CPU, 内存或盘的配置变了')
    disk=re.search(r'压缩盘 页 (\d+) 查表 (\d+) 解压 (\d+) 读 (\d+) 写 (\d+) 行  可写页 已用 (\d+) 剩余 (\d+)  状态 0 错误 0',text)
    video=re.search(r'VGA 640x(?:480|400)  帧 (\d+)  丢帧 (\d+)  溢出 0  HDMI 帧 \d+  缺行 0',text)
    net=re.search(r'1000 Mb/s  收 (\d+) 发 (\d+)  IRQ10 \d+  坏帧 0  溢出 0  丢包 0',text)
    if not (disk and video and net):
        raise ValueError(name+' 的盘, 帧或网卡计数异常')
    return tuple(map(int,disk.groups()+video.groups()+net.groups()))


def check(root,hz,images=False):
    stamps=json.loads((root/'samples.json').read_bytes())
    names=['now','after-9min','after-36min','after-62min','status-1419','status-1440','after-120min']
    times=[stamps[k] for k in names]
    samples=[status(root,k,hz) for k in names]
    elapsed=(times[-1]-times[0])/1e9
    base=samples[0]
    if not (elapsed>=7200 and base[0]>=262144 and base[1]>=base[2]>0 and min(base[3:7])>0):
        raise ValueError('未满两小时或无有效读写')
    for i,r in enumerate(samples[1:]):
        prev=samples[i]
        if not (times[i]<times[i+1] and r[:7]==base[:7] and r[7]>prev[7] and r[8]==base[8] and r[9]>prev[9]):
            raise ValueError('观察期间写盘, 时刻, VGA 帧或网络计数异常')
    pages=sum(base[5:7])
    size=FD_BASE-(32<<20)-4096-pages*4096
    row=load((root/'load.log').read_text(),size,(32<<20)+4096)
    product=status(root,'product',hz)
    saved=status(root,'saved',hz)
    off=status(root,'off',hz)
    if (any(v[0]!=base[0] or sum(v[5:7])!=pages for v in (product,saved,off)) or
            not (base[2]<product[2]<=saved[2]<=off[2] and base[4]<saved[4]<=off[4] and
                 base[5]<off[5] and samples[-1][7]<product[7]<saved[7]<off[7])):
        raise ValueError('计算器, 记事本和关机时的压缩盘或画面进度不对')
    if f'取回 {off[5]} 页' not in (root/'export.log').read_text():
        raise ValueError('关机和导出的页数不同')
    raw=(root/'CALC486.TXT').read_bytes()
    entry=(root/'calc486.dir').read_bytes()
    # 计算器的剪贴板在正数前留了一个空格. 文件和短目录项都按字节核对.
    if (raw!=f' {486*7010}'.encode() or len(entry)!=32 or entry[:12]!=b'CALC486 TXT ' or
            struct.unpack_from('<I',entry,28)[0]!=len(raw) or
            f'CALC486  TXT         {len(raw)} ' not in (root/'fat.log').read_text() or
            'not found' not in (root/'original.log').read_text()):
        raise ValueError('FAT 文件名, 长度或计算结果不对')
    reuse=(root/'reuse.log').read_text()
    again=status(root,'reopened',hz)
    if (f'复用 DDR 内的盘, 已写 {off[5]} 页' not in reuse or '网线装盘' in reuse or
            sum(again[5:7])!=pages or again[5]<off[5] or not 0<again[7]<off[7]):
        raise ValueError('重新启动没有沿用 DDR 的写入或帧计数没有重新开始')
    if images:
        import numpy as np
        from PIL import Image

        def rgb(name):
            with Image.open(root/(name+'.png')) as image:
                if image.size!=(1280,720):
                    raise ValueError(name+' 的 HDMI 采集尺寸不对')
                return np.asarray(image.convert('RGB'),np.int16)
        idle=rgb('after-120min')
        def changes(name):
            return np.count_nonzero(np.max(np.abs(rgb(name)-idle),axis=2)>25)
        if (idle.std()<25 or any(changes(k)>3000 for k in ('hdmi','after-36min','after-62min')) or
                any(changes(k)<50000 for k in ('product','saved','shutdown','off','reopened'))):
            raise ValueError('没有看到稳定的桌面或启动应用后的画面变化')
        # 重开窗口时向右下各挪了 132 像素. 取七个字的范围, 把光标留在右边.
        def ink(name,x,y):
            with Image.open(root/(name+'.png')) as image:
                return np.asarray(image.convert('L'))[y:y+14,x:x+84]<120
        first=ink('paste',189,72)
        if (not np.all(first.reshape(14,7,12).sum(axis=(0,2))>35) or
                not np.array_equal(first,ink('saved',189,72)) or
                not np.array_equal(first,ink('reopened',321,204))):
            raise ValueError('粘贴, 保存和重启后这三次看到的七位数字不一致')
    print(f"网线装盘 {row['seconds']} 秒, 桌面观察 {elapsed:.1f} 秒, VGA 丢帧 {base[8]} 至 {samples[-1][8]}, "
          f"关机 {off[8]}, 写入页 {base[5]} 至 {off[5]}, CALC486.TXT 为 {raw!r}, 复用通过")
    return dict(seconds=elapsed,load=row['seconds'],pages=pages,used=off[5],text=raw.decode(),
                drops=[base[8],samples[-1][8],off[8]],frames=samples[-1][7]-base[7])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--images',action='store_true')
    args=p.parse_args()
    check(args.folder,50000000,args.images)
