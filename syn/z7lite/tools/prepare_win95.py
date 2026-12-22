#!/usr/bin/env python3
"""从已装好 Win95 的原始盘制作验收盘副本. 不提供系统镜像, 不改原盘或设备设置."""
import argparse
from pathlib import Path
import shutil
import subprocess

from check_win95 import FILES, partition

BUILD = Path(__file__).resolve().parents[1]/'build'
STARTUP = 'WINDOWS/Start Menu/Programs/StartUp'


def prepare(source, output, web=False, lba=None, startup=STARTUP, prx=False, prx_test=False, compare=False, mandel=False, coop=False, dense=False):
    lba = partition(source, lba)
    startup = startup.strip('/')
    if not startup or any(c in startup for c in '*?:'):
        raise ValueError('请用从 C 盘根目录算起的启动组路径')
    target = f'::/{startup}/'
    # 两个纯 CPU 版本的启动组路径也保持一样. dense 是逐步计算的那一份.
    if dense:
        mandel=True
    if compare or mandel or coop:
        name = 'COOP.EXE' if coop else 'MANDEL.EXE' if mandel else 'RACE.EXE'
        folder = BUILD
    elif prx or prx_test:
        name = 'PRXPAIR.EXE' if prx else 'PRXTEST.EXE'
        folder = BUILD.parents[1]/'prx100/build'
        if prx:
            folder = folder/'wire'
    else:
        name = 'Z7WEB.EXE' if web else 'Z7TEST.EXE'
        folder = BUILD
    binary = folder/('dense.exe' if dense else name.lower())
    data = binary.read_bytes()
    if len(data)<512 or data[:2]!=b'MZ':
        raise ValueError('找不到有效的 Win32 测试程序')
    subprocess.run(['mdir','-i',f'{source}@@{512*lba}',target], check=True, stdout=subprocess.DEVNULL)
    device = f'{output}@@{512*lba}'
    # 绝不把以前的结果带到这一次. 留在启动组里的另一个测试还会抢同一组端口.
    with output.open('xb') as dst:
        with source.open('rb') as src:
            shutil.copyfileobj(src, dst, 1024*1024)
    programs = ('Z7WEB.EXE', 'Z7TEST.EXE', 'PRXPAIR.EXE', 'PRXTEST.EXE', 'RACE.EXE', 'MANDEL.EXE', 'COOP.EXE')
    results = FILES + ('PRXLOG.TXT','PRXDATA.BIN','RACELOG.TXT','RACEDATA.BIN')
    for path in [target+f for f in programs] + ['::/'+f for f in results]:
        exists = subprocess.run(['mdir','-i',device,path], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL).returncode==0
        if exists:
            subprocess.run(['mdel','-i',device,path], check=True)
    subprocess.run(['mcopy','-m','-i',device,binary,target+name], check=True)
    check = subprocess.check_output(['mcopy','-i',device,target+name,'-'])
    if check!=data:
        raise IOError(f'{name} 回读不符')
    print(f'已写入 {output}, FAT 起点 LBA {lba}, {target}{name} 共 {len(data)} 字节, 回读通过')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('output',type=Path,help='尚不存在的输出文件')
    p.add_argument('--lba',type=int,help='默认取 MBR 第一个 FAT 分区的起点')
    p.add_argument('--startup',default=STARTUP,help='启动组目录, 默认使用英文 Windows 的路径')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--web',action='store_true',help='启动 Z7 网页服务, Win95 先配 DHCP')
    mode.add_argument('--prx',action='store_true',help='启动 PRX100 联调程序, Win95 先配 192.0.2.86/24')
    mode.add_argument('--prx-test',action='store_true',help='启动 PRX100 Win32 读写自检')
    mode.add_argument('--dense',action='store_true',help='逐步渲染基线, 不检查重复坐标')
    mode.add_argument('--mandel',action='store_true',help='启动 640x384 定点渲染, 桌面先配为 1024x768x32')
    mode.add_argument('--coop',action='store_true',help='启动协同分形渲染, 需要 4870h 设备和 1024x768x32 桌面')
    mode.add_argument('--compare',action='store_true',help='启动 486 计时和真彩色检查, 磁盘先配好 32 位色')
    args = p.parse_args()
    try:
        prepare(args.source,args.output,args.web,args.lba,args.startup,args.prx,args.prx_test,args.compare,args.mandel,args.coop,args.dense)
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        raise SystemExit(str(e)) from None


if __name__=='__main__':
    main()
