#!/usr/bin/env python3
"""在 A9 上启动自修改代码盘. 核对 E9 输出, 进程退出状态, 镜像和程序摘要."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess

from run import Board, BUILD, HOME


def cmd(a9):
    return ['./qemu-a9/bin/qemu-system-i386' if a9 else 'qemu-system-i386',
            '-M','isapc','-accel','tcg,thread=single,tb-size=32','-cpu','486,-fpu','-m','32',
            '-net','none','-serial','none','-monitor','none','-display','none','-vga','none',
            '-device','isa-vga,vgamem_mb=8','-device','isa-debug-exit,iobase=0xf4,iosize=1',
            '-debugcon','stdio','-boot','c','-drive','if=ide,file=smc.img,format=raw,snapshot=on']


def check(row):
    disk=hashlib.sha256((BUILD/'smc.img').read_bytes()).hexdigest()
    if (row['arch']!='armv7l' or row['command']!=cmd(row['a9']) or
            not re.fullmatch('[0-9a-f]{64}',row['binary']) or row['disk']!=disk or
            row['status']!=33 or row['output']!='Z7 SMC PASS\r\n'):
        raise ValueError(f'实板自修改代码测试失败, {row}')
    print('同页写, 跨页指令和当前翻译块自修改通过, A9 程序',row['binary'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('--a9',action='store_true')
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--out',type=Path)
    mode.add_argument('--replay',type=Path)
    args=p.parse_args()
    if args.replay:
        check(json.loads(args.replay.read_bytes()))
        return
    b=Board(args.board)
    b.copy(BUILD/'smc.img')
    command=cmd(args.a9)
    head=f'cd {HOME} && '
    report=b.run(head+'uname -m && sha256sum smc.img "$(command -v '+command[0]+')"')
    arch,disk,binary=report.splitlines()
    result=subprocess.run(b.ssh+[head+'timeout 25 taskset -c 1 '+shlex.join(command)],
                          stdout=subprocess.PIPE,timeout=35)
    row=dict(arch=arch,disk=disk.split()[0],binary=binary.split()[0],command=command,a9=args.a9,
             status=result.returncode,output=result.stdout.decode('ascii',errors='replace'))
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(row,indent=2)+'\n')
    check(row)


if __name__=='__main__':
    main()
