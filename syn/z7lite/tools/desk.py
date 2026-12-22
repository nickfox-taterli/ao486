#!/usr/bin/env python3
"""把 Go 控制台放在 Z7 上, 浏览器通过网线直连. 管理台停掉时也结束它启动的客机."""
import argparse
import json
import os
import re
import shlex
import time
import urllib.request

from run import Board, BUILD, HOME

DIR='/dev/shm/ao486'



def install(board,a9):
    files=[BUILD/'desk-arm']
    if not files[0].is_file():
        raise SystemExit('请先执行 make desk')
    # 解压运行包时优先用包里现成的文件. 在源码树里也能单独换新版 PS 程序.
    board.vbe_rom(required=False)
    for name in ['ao486','compare.img','linux-128.az7','net-128.az7','lab-128.az7','lab.cpio.gz',
                 'initramfs.cpio.gz','linux/bzImage']:
        path=BUILD/name
        if name=='ao486' and not path.is_file():
            path=BUILD/'board'/name
        if name=='linux/bzImage':
            path=BUILD.parents[1]/'prx100/build/linux/bzImage'
        if path.is_file():
            files.append(path)
    report=BUILD.parents[2]/'results.html'
    if report.is_file():
        files.append(report)
    probe=BUILD/'board/probe'
    if probe.is_file():
        files.append(probe)
    net=[BUILD/'net'/name for name in ('bzImage','initramfs.cpio.gz')]
    if all(path.is_file() for path in net):
        board.run(f'mkdir -p {HOME}/net')
        board.copy(*net,name='net/')
    if a9:
        path=BUILD/'qemu-a9/qemu-system-i386'
        if not path.is_file():
            raise SystemExit("请先构建或解压 A9 专用版 QEMU")
        # QEMU 从程序的上级目录找 share, 沿用板上 Debian 自带的固件.
        board.run(f'''set -e
cd {HOME}
mkdir -p qemu-a9/bin qemu-a9/share
test -r /usr/share/seabios/bios.bin
test -r /usr/share/qemu/linuxboot.bin
ln -sfnT /usr/share/seabios qemu-a9/share/qemu-firmware
ln -sfnT /usr/share/qemu qemu-a9/share/qemu''')
        board.copy(path,name='qemu-a9/bin/')
        board.run(f'chmod u+x {HOME}/qemu-a9/bin/qemu-system-i386')
    board.copy(*files)
    board.run(f'cd {HOME} && chmod u+x desk-arm ao486 probe')


def launch(board,args):
    cmd=['./desk-arm','-addr',f'0.0.0.0:{args.port}','-cache',str(args.cache),
         '-disk',args.disk,'-start',args.start]
    if args.vbe_hp:
        cmd.append('-vbe-hp')
    if args.pair:
        cmd.append('-pair')
    prefix='export PATH="$PWD/qemu-a9/bin:$PATH"' if args.a9 else ''
    if args.a9:
        board.run(f'test -x {HOME}/qemu-a9/bin/qemu-system-i386')
    script=f'''set -e
cd {HOME}
d={DIR}
mkdir -p "$d"
{prefix}
nohup taskset -c 0 {shlex.join(cmd)} >"$d/desk.log" 2>&1 </dev/null &
echo $! >"$d/desk.pid"
'''
    board.run(script)
    host=board.target.rsplit('@',1)[-1]
    url=f'http://{host}:{args.port}'
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(155):
        try:
            with client.open(url+'/api/status',timeout=2) as r:
                data=json.load(r)
            if args.start and (not data.get('run') or data['profile']['id']!=args.start):
                raise SystemExit('管理台已启动, 客机未启动. 请检查启动项和所需文件.\n'+
                                 board.run(f'tail {DIR}/desk.log')+url+'/')
            print(json.dumps(data,ensure_ascii=False))
            print(url+'/')
            return
        except OSError:
            time.sleep(.25)
    raise SystemExit(f'没有通过网线连上 {url}, 板上日志如下\n'+board.run(f'tail {DIR}/desk.log'))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.getenv('Z7_BOARD','root@z7lite'))
    p.add_argument('action',choices=['deploy','start','stop','log'])
    p.add_argument('--port',type=int,default=7010)
    p.add_argument('--cache',type=int,choices=(8,16,32,64,96,128),default=128)
    p.add_argument('--vbe-hp',action='store_true',help='PL 的 Windows 启动项启用显存直连')
    p.add_argument('--pair',action='store_true',help='在 eth0 接入 PRX100, 管理台直接提供 /pair/ 页面')
    p.add_argument('--a9',action='store_true',help='使用工作目录里的 qemu-a9, 保留系统自带版本')
    p.add_argument('--start',default='pl-dos',help='例如 pl-net, pl-test 或 tcg-linux')
    p.add_argument('--disk',default='win95.img',help='板上工作目录里的系统盘文件名')
    a=p.parse_args()
    if not 1<=a.port<=65535 or a.port==8086:
        p.error('请选择可用的 TCP 端口, 8086 留给客机')
    b=Board(a.board)
    if a.action=='log':
        print(b.run(f'tail -40 {DIR}/desk.log'),end='')
        return
    if a.action!='stop' and (a.disk in ('.','..') or not re.fullmatch('[a-zA-Z0-9._-]+',a.disk)):
        p.error('磁盘请用板上文件名')
    if a.action=='stop':
        b.stop_desk()
        return
    if a.vbe_hp and not b.check()['hp']:
        p.error('显存直连需要 HP0 位流')
    b.stop()
    if a.action=='deploy':
        install(b,a.a9)
    launch(b,a)


if __name__=='__main__':
    main()
