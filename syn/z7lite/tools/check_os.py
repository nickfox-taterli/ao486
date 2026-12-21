#!/usr/bin/env python3
"""从键盘操作 Z7-Lite 上的客机, 从串口和写回的 FAT 盘核对结果."""
import argparse
from pathlib import Path
import os
import re
from statistics import median
import subprocess
import time

from ctl import Console
from run import Board, BUILD, HOME


class Check:
    def __init__(self, c, out):
        self.c, self.out = c, out
        self.cursor = 0
        self.serial = b''

    def wait(self, test, seconds, reason):
        deadline = time.monotonic()+seconds
        while time.monotonic() < deadline:
            if test():
                return
            if not self.c.status()['run']:
                raise RuntimeError('客机已经停下')
            time.sleep(.25)
        raise TimeoutError(reason)

    def received(self, marker, seconds=40):
        def read():
            self.serial = self.c.ask(b'com1')
            return marker in self.serial[self.cursor:]
        self.wait(read, seconds, f'串口没收到 {marker!r}')
        part = self.serial[self.cursor:]
        self.cursor = len(self.serial)
        return part.replace(b'\r', b'')

    def send(self, cmd):
        self.c.write(cmd+'\n')
        self.wait(lambda: self.c.status()['keyboard']==0, 30, '键盘输入堵住了')

    def capture(self, name):
        self.c.frame().save(self.out/f'{name}.png')
        for kind in ('text', 'com1', 'status'):
            (self.out/f'{name}.{kind}').write_bytes(self.c.ask(kind.encode()))

    def boot(self, mode):
        if mode=='linux':
            log = self.received(b'Linux z7lite ', 460)
            self.wait(lambda: b'ao486:/#' in self.c.ask(b'text'), 35, '没有看到 shell')
            report = log+self.c.ask(b'com1')[self.cursor:]
            if b'i486' not in report or b'GeniuneAO486' not in report:
                raise RuntimeError('Linux 处理器信息不对')
        else:
            self.wait(lambda: b'A:\\>' in self.c.ask(b'text'), 45, '没有看到 FreeDOS 命令行')
        s = self.c.status()
        print(f"{mode} 命令行可用, 本次启动已经过 {s['seconds']} 秒, 客机 {s['ram']} MiB", flush=True)
        self.capture(mode+'-boot')

    def linux(self, token, big):
        self.send(f'mount -t vfat /dev/sda1 /mnt && echo {token} >/mnt/z7check.txt')
        self.send('umount /mnt && echo flushed >/dev/ttyS0')
        self.received(b'flushed')
        self.send('mount -t vfat /dev/sda1 /mnt && cat /mnt/z7check.txt >/dev/ttyS0')
        self.received(token.encode())
        self.send('cat /mnt/z7check.txt && umount /mnt')
        print('IDE 写文件, 卸载再挂载并读回通过', flush=True)
        self.send("""awk 'BEGIN {print 3.25*4}' >/dev/ttyS0""")
        answer = self.received(b'13\r\n')
        if b'13' not in answer.splitlines():
            raise RuntimeError(f'软件浮点计算不对, 收到 {answer!r}')
        print('软件浮点通过', flush=True)
        self.send('dd if=/dev/input/event1 of=/tmp/e bs=16 count=4')
        time.sleep(2)
        self.c.mouse(-17, 9, 1)
        time.sleep(.5)
        self.c.mouse(0, 0)
        self.send('od -x /tmp/e; od -x /tmp/e >/dev/ttyS0; echo mouse-end >/dev/ttyS0')
        events = self.received(b'mouse-end').lower()
        for row in [b'0001 0110 0001 0000', b'0002 0000 ffef ffff', b'0002 0001 0009 0000']:
            if row not in events:
                raise RuntimeError(f'鼠标数据不对, 收到 {events!r}')
        print('PS/2 左键, X=-17, Y=9 通过', flush=True)
        self.send('echo ready >/dev/ttyS0; read val </dev/ttyS0; echo got-$val >/dev/ttyS0')
        self.received(b'ready')
        time.sleep(.5)
        self.c.send(b'S'+token.encode()+b'\n')
        self.received(b'got-'+token.encode())
        print('COM1 接收和发送通过', flush=True)
        if big:
            start = time.monotonic()
            self.send('dd if=/dev/zero of=/tmp/ram bs=4096 count=2048')
            self.send('free; cksum /tmp/ram >/dev/ttyS0')
            self.received(b'2532515601 8388608 /tmp/ram', 800)
            print(f'tmpfs 8 MiB 文件写入和校验通过, 总用时 {time.monotonic()-start:.2f} 秒', flush=True)
            self.send('ls -l /tmp/ram && rm /tmp/ram')

    def dos(self, token, repeat):
        start = self.c.status()['exchanges']
        results = []
        for i in range(repeat):
            self.send('z7bench')
            def finished():
                screen = self.c.ask(b'text').rstrip().split(b'A:\\>z7bench')[-1]
                if b'Z7BENCH FAIL' in screen:
                    raise RuntimeError('客机测试程序失败')
                return (screen.endswith(b'A:\\>') and b'Z7BENCH PASS' in screen and
                        self.c.status()['exchanges']==start+1024*(i+1))
            self.wait(finished, 60, 'Z7BENCH 没有完成, 或 ARM 端计数不符')
            rows = re.findall(rb'(\d+) ms +PASS', self.c.ask(b'text'))[-3:]
            if len(rows)!=3:
                raise RuntimeError('没有读到三项耗时')
            result = tuple(int(x) for x in rows)
            results.append(result)
            print(f'第 {i+1} 轮整数, 内存, 端口用时 {result} ms', flush=True)
        print('三项中位数', tuple(map(median, zip(*results))), 'ms', flush=True)
        self.capture('bench')
        self.send(f'echo {token}>C:\\Z7CHECK.TXT')
        # 等到 FAT 写完并且命令行重新出现. 键盘队列空了不代表 DOS 已经关好文件.
        def written():
            screen = self.c.ask(b'text').rstrip()
            return token.encode() in screen and screen.endswith(b'A:\\>')
        self.wait(written, 25, 'FreeDOS 写盘后没有回到命令行')
        self.send('type C:\\Z7CHECK.TXT')
        self.wait(lambda: token.encode() in self.c.ask(b'text').splitlines(), 25, 'FreeDOS 读写没有通过')
        print('FreeDOS 读写 IDE 通过', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board', default=os.environ.get('Z7_BOARD','root@z7lite'))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--ram', type=int, default=32)
    p.add_argument('--attach', action='store_true', help='复用刚启动的客机, 默认检查 scratch.img')
    p.add_argument('--big', action='store_true', help='Linux 还要校验 8 MiB 文件')
    p.add_argument('--repeat', type=int, default=1, help='在 DOS 下跑几轮 Z7BENCH')
    p.add_argument('--no-cache', action='store_true')
    p.add_argument('mode', choices=['linux','dos'])
    args = p.parse_args()
    if args.repeat < 1:
        p.error('--repeat 必须大于零')
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    board = Board(args.board)
    hdd = 'scratch.img'
    if not args.attach:
        board.check()
        board.stop()
        hdd = 'ao486-check.img'
        subprocess.run(['rsync','-azS','--checksum',BUILD/'board/scratch.img',
                        args.board+':'+HOME+'/'+hdd], check=True)
        board.start(args.mode,args.ram,hdd,True,not args.no_cache)
    c = Console(args.board)
    check = Check(c, out)
    try:
        check.boot(args.mode)
        token = 'z7-'+args.mode+'-'+str(c.status()['pid'])
        if args.mode=='linux':
            check.linux(token,args.big)
        else:
            check.dos(token,args.repeat)
        time.sleep(1)
        check.capture(args.mode+'-done')
    except Exception:
        check.capture(args.mode+'-error')
        raise
    finally:
        c.close()

    disk = out/(args.mode+'.img')
    subprocess.run(['rsync','-azS',args.board+':'+HOME+'/'+hdd,disk], check=True)
    result = subprocess.check_output(['mcopy','-i',str(disk)+'@@32256','::Z7CHECK.TXT','-'])
    expected = token.encode() + (b'\r\n' if args.mode=='dos' else b'\n')
    if result != expected:
        raise RuntimeError(f'主机读回 FAT 数据不对, 收到 {result!r}')
    print('主机单独读回 FAT 文件通过', result)


if __name__=='__main__':
    main()
