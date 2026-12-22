#!/usr/bin/env python3
"""在板上计时. 两条路径各自跑同一块 Win95 盘的临时副本, 不保存客机写入."""
import argparse
import json
import os
from pathlib import Path
import re
import select
import socket
import subprocess
import time

D = Path('/dev/shm/ao486')
PORT = '8086'
MARKS = ['START','ALU','MEMORY','DISK','RGB','END','DATA','PASS']
ROW_MARKS = [f'ROW{n}' for n in range(16,385,16)]
DRAW_MARKS = ['START','DRAW',*ROW_MARKS,'DATA','PASS']


def capture(path):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(15)
        s.connect(str(D/'timing.qmp'))
        stream = s.makefile('rb')
        if 'QMP' not in json.loads(stream.readline()):
            raise RuntimeError('QEMU 没有应答')
        for msg in [dict(execute='qmp_capabilities'),
                    dict(execute='screendump', arguments=dict(filename=str(path))),
                    dict(execute='x-query-jit')]:
            s.sendall(json.dumps(msg).encode()+b'\n')
            while True:
                reply=json.loads(stream.readline())
                if 'return' in reply:
                    if msg['execute']=='x-query-jit':
                        return reply['return']['human-readable-text']
                    break
                if 'error' in reply:
                    if msg['execute']=='x-query-jit' and reply['error'].get('class')=='CommandNotFound':
                        return ''
                    raise RuntimeError(reply)


def command(args):
    if args.cpu == 'pl':
        return ['./ao486', '--ram',str(args.ram),'--hdd',args.disk,
                '--vbe','vgabios-vbe.bin','--http',PORT]+(['--vbe-hp'] if args.vbe_hp else [])
    tcg='tcg,thread=single'+(f',tb-size={args.tb}' if args.tb else '')
    exe='./qemu-a9/bin/qemu-system-i386' if args.a9 else 'qemu-system-i386'
    assist=['-device',f'z7-io,rows=on,stats={D}/race.meters'] if getattr(args,'coop',False) else []
    return [exe,'-M','isapc','-accel',tcg,'-cpu','486,-fpu',
            '-m',str(args.ram),'-display','none','-monitor','none','-serial','none',
            '-qmp',f'unix:{D}/timing.qmp,server=on,wait=off','-no-reboot',
            '-vga','none','-device','isa-vga,vgamem_mb=8','-debugcon','stdio',
            '-netdev',f'user,id=n,restrict=on,hostfwd=tcp:127.0.0.1:{PORT}-10.0.2.15:80',
            *assist,'-device','ne2k_isa,iobase=0x300,irq=10,netdev=n,mac=02:48:60:70:10:01',
            '-boot','c','-drive','file='+args.disk+',if=ide,format=raw,snapshot=on']


def run(args):
    D.mkdir(exist_ok=True)
    # 先拿锁再清旧记录. 两个计时程序共用端口和 QMP, 晚来的一方不能动前一轮的文件.
    import fcntl
    with (D/'win95.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('板上已有 Windows 95 计时在跑, 等它结束再试') from None
        for name in ('race.log','race.json','race.ppm','race.vga'):
            (D/name).unlink(missing_ok=True)
        measure(args)


def measure(args):
    cmd=['taskset','-c','1']+command(args)
    print(cmd, flush=True)
    monitor=D/'timing.qmp'
    monitor.unlink(missing_ok=True)
    if args.coop:
        (D/'race.meters').unlink(missing_ok=True)
    start=time.monotonic()
    marks=DRAW_MARKS if args.mandel else MARKS
    times={}
    pending=b''
    log=D/'race.log'
    result=dict(cpu=args.cpu,cmd=cmd,times=times)
    with log.open('wb') as file, subprocess.Popen(cmd,stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as p:
        try:
            while time.monotonic()-start<480:
                if not select.select([p.stdout],[],[],2)[0]:
                    if p.poll() is None:
                        continue
                    break
                chunk=os.read(p.stdout.fileno(),16384)
                t=round(time.monotonic()-start,6)
                if not chunk:
                    break
                file.write(chunk)
                file.flush()
                pending+=chunk
                while b'\n' in pending:
                    line, pending = pending.split(b'\n',1)
                    if b'RACE ' not in line and not line.startswith(b'COOP '):
                        continue
                    msg=line.decode(errors='replace').strip()
                    print(t,msg,flush=True)
                    if msg.startswith('RACE '):
                        field=msg.split()[1]
                        if field in marks+['FAIL']:
                            if field in times:
                                raise RuntimeError(f'重复的客机计时标记 {field}')
                            times[field]=t
                        if field=='DATA':
                            result['report']=msg
                if 'PASS' in times or 'FAIL' in times:
                    break
            if p.poll() is not None:
                raise RuntimeError(log.read_bytes()[-1600:])
            time.sleep(1)
            if args.cpu=='tcg':
                # 统计翻译块要遍历缓存, 放在 E9 结束和取图之后.
                result['jit']=capture(D/'race.ppm')
            else:
                result['status']=json.loads((D/'status').read_bytes())
                if result['status']['pid']!=p.pid:
                    raise RuntimeError('这份状态来自另一次启动')
                (D/'race.vga').write_bytes((D/'vga').read_bytes())
            (D/'race.json').write_text(json.dumps(result,indent=2)+'\n')
            if list(times)!=marks:
                raise RuntimeError('没有收全 486 报告, 请检查日志和画面')
            print('Win95 PASS')
        finally:
            p.terminate()
            try:
                p.wait(4)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cpu',choices=['pl','tcg'])
    parser.add_argument('--disk',default='race.img')
    parser.add_argument('--ram',type=int,default=128)
    parser.add_argument('--vbe-hp',action='store_true',help='让 PL 直接访问 8 MiB 线性显存')
    parser.add_argument('--a9',action='store_true',help='使用单独构建的 A9 版 QEMU')
    parser.add_argument('--mandel',action='store_true',help='按渲染行号记录进度')
    parser.add_argument('--coop',action='store_true',help='由另一侧处理每行定点迭代')
    parser.add_argument('--tb',type=int,choices=(0,8,16,32,64,96,128),default=0,
                        help='TCG 翻译缓存的 MiB 数, 0 采用默认值')
    args=parser.parse_args()
    if args.coop:
        args.mandel=True
        if args.cpu=='tcg' and not args.a9:
            parser.error('协同渲染需要 --a9')
    if args.cpu=='tcg' and args.vbe_hp:
        parser.error('只有 PL 能使用 HP0')
    if args.cpu=='pl' and (args.a9 or args.tb):
        parser.error('只有 TCG 能选择 QEMU 和翻译缓存')
    if not 8<=args.ram<=128 or not re.fullmatch('[0-9A-Za-z._-]+',args.disk):
        parser.error('请用工作目录的镜像, 内存范围 8 到 128 MiB')
    run(args)
