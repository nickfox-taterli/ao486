#!/usr/bin/env python3
"""在主机通过已有 SSH 连接看 7010 状态, 操作 PS/2 和 COM1."""
import argparse
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys
from threading import Lock
import time
import zlib

# 两块板都有 check_win95.py. 只借用键盘表, 别让别的工具也从 PRX100 那里加载.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from prx100.tools.inputs import CODES, text_keys
sys.path.pop(0)

# 这个小助手在 PS 上用系统 Python 执行. 文件名固定, 不需要额外的服务进程.
PIPE = """
import socket, sys, zlib, struct, fcntl
from pathlib import Path
root=Path(sys.argv[1])
sock=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
sock.settimeout(1)
stamp=None

def picture():
    with (root/'vga').open('rb') as f:
        # 真彩色窗口有时只换几行, 取完数据就放开锁, 压缩不挡写屏.
        fcntl.flock(f,fcntl.LOCK_SH)
        raw=f.read()
    return zlib.compress(raw,1)

for line in sys.stdin.buffer:
    action=line.rstrip()
    try:
        if action==b'changed':
            vga=root/'vga'
            latest=vga.stat().st_mtime_ns
            data=picture() if stamp!=latest else b''
            stamp=latest
        elif action==b'cursor':
            data=str((root/'com1').stat().st_size).encode()
        elif action.startswith((b'com1:',b'log:')):
            name,pos=action.split(b':',1)
            with (root/name.decode()).open('rb') as stream:
                stream.seek(int(pos))
                data=stream.read()
        elif action in (b'status',b'vga',b'text',b'com1'):
            data=picture() if action==b'vga' else (root/action.decode()).read_bytes()
        else:
            sock.sendto(bytes.fromhex(action.decode()),str(root/'input'))
            data=b''
        size=len(data)
    except (OSError, ValueError) as error:
        data=str(error).encode()
        size=-len(data)
    sys.stdout.buffer.write(struct.pack('!i',size)+data)
    sys.stdout.buffer.flush()
"""

SET1 = {"esc": 1, "backspace": 14, "tab": 15, "enter": 28, "ctrl": 29, "shift": 42,
        "rshift": 54, "alt": 56, "space": 57, " ": 57, "\n": 28, "\r": 28, "\t": 15,
        "\b": 14, "capslock": 58, "numlock": 69, "f11": 87, "f12": 88,
        "home": 71, "up": 72, "pgup": 73, "left": 75, "right": 77, "end": 79,
        "down": 80, "pgdn": 81, "insert": 82, "delete": 83, "del": 83,
        "win": 91, "rwin": 92, "rctrl": 29, "ralt": 56, "\\": 43, "`": 41}
for row, first in [("1234567890-=", 2), ("qwertyuiop[]", 16), ("asdfghjkl;'", 30),
                   ("zxcvbnm,./", 44), ([f"f{i}" for i in range(1, 11)], 59)]:
    SET1.update({name: first+i for i, name in enumerate(row)})


def event(key, up=False):
    name = key.lower()
    sc = CODES[name]
    return bytes((SET1[name], sc & 255, up | ((sc > 255) << 1)))


def chord(keys):
    return b''.join(event(k) for k in keys) + b''.join(event(k, True) for k in reversed(keys))


class Console:
    def __init__(self, target, state='/dev/shm/ao486', http=None):
        args = ['python3', '-u', '-c', PIPE, state]
        if target != 'local':
            ssh = ['ssh','-T','-oBatchMode=yes','-oConnectTimeout=6','-oServerAliveInterval=5',
                   '-oServerAliveCountMax=3']
            if http:
                ssh += ['-oExitOnForwardFailure=yes','-L',f'127.0.0.1:{http}:127.0.0.1:{http}']
            args = ssh+[target, shlex.join(args)]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.lock = Lock()

    def close(self):
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        self.proc.stdout.close()

    def ask(self, action):
        with self.lock:
            self.proc.stdin.write(action+b'\n')
            self.proc.stdin.flush()
            raw = self.proc.stdout.read(4)
            if len(raw) != 4:
                raise OSError("板卡连接中断")
            n, = struct.unpack('!i', raw)
            result = self.proc.stdout.read(abs(n))
            if n < 0:
                raise OSError(result.decode())
            if len(result) != n:
                raise OSError("快照不完整")
            return result

    def status(self):
        return json.loads(self.ask(b'status'))

    def serial_since(self, offset):
        return self.ask(f'com1:{offset}'.encode())

    def debug_since(self, offset):
        return self.ask(f'log:{offset}'.encode())

    def frame(self):
        # 双机验收从仓库的另一个目录导入控制台, 这时按包名找渲染器.
        if __package__:
            from .frame import render
        else:
            from frame import render
        return render(zlib.decompress(self.ask(b'vga')))

    def send(self, command):
        if len(command) > 4096:
            raise ValueError("一次输入太长")
        self.ask(command.hex().encode())

    def key(self, *names):
        if len(names)<2:
            self.send(b'K'+chord(names))
            return
        # 组合键先按住修饰键, 再发下一个. 太快一起松开时 Win95 会漏掉 Ctrl.
        events = [(event(k), event(k, True)) for k in names]
        for down, _ in events:
            self.send(b'K'+down)
            time.sleep(.13)
        for _, up in reversed(events):
            self.send(b'K'+up)
            time.sleep(.08)

    def write(self, text):
        data = b''.join(chord(keys) for keys in text_keys(text))
        for i in range(0, len(data), 3000):
            self.send(b'K'+data[i:i+3000])

    def mouse(self, x, y, buttons=0):
        if max(abs(x), abs(y)) > 4096 or not 0 <= buttons <= 7:
            raise ValueError("鼠标数据超出范围")
        while True:
            dx, dy = [max(-127, min(127, d)) for d in (x, y)]
            self.send(struct.pack('BbbB', ord('M'), dx, dy, buttons))
            x, y = x-dx, y-dy
            if not (x or y):
                return


def options(p):
    p.add_argument('--board', default=os.environ.get('Z7_BOARD', 'root@z7lite'))
    p.add_argument('--state', default='/dev/shm/ao486')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    options(p)
    sub = p.add_subparsers(dest='cmd', required=True)
    for cmd in ['status', 'text', 'com1', 'stop']:
        sub.add_parser(cmd)
    sub.add_parser('key').add_argument('keys', nargs='+')
    for cmd in ['type', 'line', 'serial', 'frame']:
        sub.add_parser(cmd).add_argument('value')
    m = sub.add_parser('mouse')
    m.add_argument('x', type=int)
    m.add_argument('y', type=int)
    m.add_argument('--buttons', type=int, default=0)
    m.add_argument('--click', action='store_true')
    a = p.parse_args()
    c = Console(a.board, a.state)
    try:
        if a.cmd == 'status':
            print(json.dumps(c.status(), indent=2))
        elif a.cmd in ('text', 'com1'):
            sys.stdout.buffer.write(c.ask(a.cmd.encode()))
        elif a.cmd == 'frame':
            c.frame().save(a.value)
        elif a.cmd == 'key':
            c.key(*a.keys)
        elif a.cmd in ('line', 'type'):
            c.write(a.value + ('\n' if a.cmd == 'line' else ''))
        elif a.cmd == 'mouse':
            # Win95 在同一包里先处理按下再挪动. 要点落点, 就把移动和按下分开发.
            if a.click:
                if a.x or a.y:
                    c.mouse(a.x, a.y)
                    time.sleep(0.1)
                c.mouse(0, 0, 1)
                time.sleep(0.1)
                c.mouse(0, 0)
            else:
                c.mouse(a.x, a.y, a.buttons)
        elif a.cmd == 'serial':
            c.send(b'S'+a.value.encode())
        else:
            c.send(b'Q')
    finally:
        c.close()
