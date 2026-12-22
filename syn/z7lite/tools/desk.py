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

# 只认上次从本目录启动的服务. 板上重启后 PID 文件随内存盘一起消失.
HALT = f"""set -e
cd {HOME}
d={DIR}
if test -s "$d/desk.pid"; then
    pid=$(cat "$d/desk.pid")
    case "$pid" in ''|*[!0-9]*) exit 1;; esac
    if test "$(readlink /proc/$pid/exe || :)" = "$PWD/desk-arm"; then
        kill -TERM "$pid"
        flock -w 165 "$d/desk.lock" true
    fi
    rm -f "$d/desk.pid"
fi
"""


def install(board):
    files=[BUILD/'desk-arm']
    if not files[0].is_file():
        raise SystemExit('请先执行 make desk')
    # 解压运行包时优先用包里现成的文件. 在源码树里也能单独换新版 PS 程序.
    for name in ['ao486','vgabios-vbe.bin','compare.img','linux-128.az7','net-128.az7',
                 'initramfs.cpio.gz','linux/bzImage']:
        path=BUILD/name
        if name=='linux/bzImage':
            path=BUILD.parents[1]/'prx100/build/linux/bzImage'
        if path.is_file():
            files.append(path)
    board.copy(*files)
    board.run(f'cd {HOME} && chmod u+x desk-arm ao486')


def launch(board,args):
    cmd=['./desk-arm','-addr',f'0.0.0.0:{args.port}','-cache',str(args.cache),
         '-disk',args.disk,'-start',args.start]
    script=f'''set -e
cd {HOME}
d={DIR}
mkdir -p "$d"
nohup taskset -c 0 {shlex.join(cmd)} >"$d/desk.log" 2>&1 </dev/null &
echo $! >"$d/desk.pid"
'''
    board.run(script)
    host=board.target.rsplit('@',1)[-1]
    url=f'http://{host}:{args.port}'
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(40):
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
    p.add_argument('--cache',type=int,choices=(16,32,64,96,128),default=32)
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
    b.run(HALT)
    if a.action=='stop':
        return
    b.stop()
    if a.action=='deploy':
        install(b)
    launch(b,a)


if __name__=='__main__':
    main()
