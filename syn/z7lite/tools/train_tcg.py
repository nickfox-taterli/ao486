#!/usr/bin/env python3
"""在 A9 上采集 GCC 分支计数. 带计数的模拟器和临时盘单独放, 不拿采样耗时做比较."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

from run import Board, BUILD, HOME

# 这段交给板上的 Python 执行. Linux 从串口报到后再退, 让 libgcov 有时间写完.
GUEST = r"""
import os, select, subprocess, time

q=['taskset','-c','1','qemu-system-i386','-M','isapc','-accel','tcg,thread=single,tb-size=128',
   '-cpu','486,-fpu','-net','none','-monitor','none','-display','none','-vga','none',
   '-device','isa-vga,vgamem_mb=8']
smc=q+['-m','32','-serial','none','-device','isa-debug-exit,iobase=0xf4,iosize=1','-debugcon','stdio',
       '-boot','c','-drive','if=ide,file=smc.img,format=raw,snapshot=on']
r=subprocess.run(smc,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,timeout=60)
if r.returncode!=33 or r.stdout!=b'Z7 SMC PASS\r\n':
    raise RuntimeError(r)
print('自修改代码通过',flush=True)
linux=q+['-m','128','-serial','stdio','-kernel','bzImage','-initrd','initramfs.cpio.gz',
         '-append','console=ttyS0,115200 console=tty0 earlyprintk=serial,ttyS0,115200 noapic nolapic',
         '-drive','if=ide,file=scratch.img,format=raw,snapshot=on']
with subprocess.Popen(linux,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE) as p:
    out=bytearray()
    try:
        end=time.monotonic()+240
        while time.monotonic()<end:
            if not select.select([p.stdout],[],[],2)[0]:
                continue
            data=os.read(p.stdout.fileno(),8192)
            out.extend(data)
            if not data or b'load average:' in out:
                break
        if b'Linux z7lite ' not in out or b'load average:' not in out:
            raise RuntimeError(out[-2048:])
        print('Linux 启动通过',flush=True)
    finally:
        p.terminate()
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()
            raise
"""


def train(b,windows):
    base=BUILD/'tcg'
    exe=BUILD/'qemu-train/qemu-system-i386'
    files=[BUILD/'smc.img',BUILD/'board/scratch.img',BUILD/'initramfs.cpio.gz',
           BUILD.parents[1]/'prx100/build/linux/bzImage',Path(__file__).with_name('race_board.py')]
    for path in [exe,*files]:
        if not path.is_file():
            raise SystemExit(f'缺少 {path}')
    b.stop()
    if windows:
        b.run(f'test -s {HOME}/race.img')
    stage=b.run(f'mkdir -p {HOME} && cd {HOME} && mktemp -d training.XXXXXXXX').strip()
    if not re.fullmatch(r'training\.[A-Za-z0-9]{8}',stage):
        raise ValueError('板上的临时目录名不对')
    start=f'set -e; cd {HOME}/{stage}; '
    try:
        b.run(start+'''mkdir bin share counts
ln -s /usr/share/seabios share/qemu-firmware
ln -s /usr/share/qemu share/qemu''')
        b.copy(exe,name=stage+'/bin/')
        b.copy(*files,name=stage+'/')
        # 去掉编译时路径里的 dev, shm 和 z7-train, 每次采样的计数各放各的.
        env=start+'''export PATH="$PWD/bin:$PATH" GCOV_PREFIX="$PWD/counts" GCOV_PREFIX_STRIP=3
chmod u+x bin/qemu-system-i386
'''
        subprocess.run(b.ssh+[env+'taskset -c 0 python3 -'],input=GUEST.encode(),timeout=360,check=True)
        if windows:
            subprocess.run(b.ssh+[env+f'ln -s ../race.img . && taskset -c 0 python3 -u race_board.py tcg --tb 128'],
                           timeout=550,check=True)
        base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            subprocess.run(['rsync','-az',f'{b.target}:{HOME}/{stage}/counts/',tmp+'/'],check=True)
            data=Path(tmp)
            if not (data/'tcg#libtcg_system.a.p#tcg.c.gcda').stat().st_size:
                raise ValueError('没收齐翻译器的计数')
            dest=base/'counts'
            dest.mkdir(exist_ok=True)
            for old in dest.glob('*.gcda'):
                old.unlink()
            for path in data.glob('*.gcda'):
                path.replace(dest/path.name)
            print('取回',len(list(dest.glob('*.gcda'))),'份计数, 可以用 TCG_PGO=use make tcg-a9 重新编译')
    finally:
        b.run(f'rm -rf {HOME}/{stage}')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('--windows',action='store_true',help='另跑一遍板上的 race.img')
    args=p.parse_args()
    train(Board(args.board),args.windows)
