#!/usr/bin/env python3
"""通过 SSH 给 Z7-Lite 换位流, 跑自检或启动 x86 客机."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import time

BUILD = Path(__file__).resolve().parents[1]/'build'
HOME = '/opt/ao486'
VBE_SHA='812a1ba3b1f5867089d90da22cff3253926cfe915f7c7cf58e267969cb512e47'
VBE_ROM='vgabios-vbe.bin'

# 只认上次从本目录启动的服务. 板上重启后 PID 文件随内存盘一起消失.
HALT = f"""set -e
test -d {HOME} || exit 0
cd {HOME}
d=/dev/shm/ao486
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

# 先让原进程自己收尾. 重配期间 MII 会暂时断线, 所以把日志留给下一条连接.
STOP = """python3 - <<'PY'
import fcntl, socket, time
from pathlib import Path
d = Path('/dev/shm/ao486')
d.mkdir(mode=0o700,exist_ok=True)
with (d/'lock').open('a') as lock:
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM)
        s.settimeout(2)
        s.sendto(b'Q', str(d/'input'))
        for _ in range(160):
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.05)
        else:
            raise SystemExit('等客机退出超时')
PY
"""
LOADED = 'test -s /dev/shm/ao486/loaded && sha256sum -c --status /dev/shm/ao486/loaded'
PROGRAM = """set -e
sleep 1
rm -f /dev/shm/ao486/loaded
./load.sh pc.bin.swap
./probe --info
./probe probe.rom
./probe probe.rom --no-cache
sha256sum pc.bin.swap >/dev/shm/ao486/loaded
"""


class Board:
    def __init__(self, target):
        self.target = target
        self.ssh = ['ssh', '-oBatchMode=yes', '-oConnectTimeout=4', '-oServerAliveInterval=5',
                    '-oServerAliveCountMax=4', target]

    def run(self, cmd, check=True):
        result = subprocess.run(self.ssh+[cmd], check=check, text=True, stdout=subprocess.PIPE,
                                stderr=None if check else subprocess.DEVNULL)
        return result.stdout if not result.returncode else None

    def copy(self, *paths, keep=False, name=''):
        args = ['rsync', '-azS', '-e', 'ssh -oBatchMode=yes -oConnectTimeout=5']
        if keep:
            args.append('--ignore-existing')
        subprocess.run(args+list(paths)+[self.target+':'+HOME+'/'+name], check=True)

    def vbe_rom(self,required=True):
        # 发行包不带这份 ROM. 两边的 Debian 都能提供它, 用同一份指纹核对.
        local=BUILD/VBE_ROM
        if local.is_file() and hashlib.sha256(local.read_bytes()).hexdigest()==VBE_SHA:
            self.copy(local)
            return True
        cmd=f"""cd {HOME} || exit 1
for f in {VBE_ROM} /usr/share/seabios/vgabios-isavga.bin; do
    if test -r "$f" && echo "{VBE_SHA}  $f" | sha256sum --status -c; then
        test "$f" = {VBE_ROM} || cp "$f" {VBE_ROM} || exit 1
        exit 0
    fi
done
exit 1"""
        ok=self.run(cmd,False) is not None
        if not ok and required:
            raise SystemExit("请先在主机执行 make vbe-rom 或在板上安装匹配的 seabios")
        return ok

    def stop_desk(self):
        self.run(HALT)

    def stop(self):
        # 先让管理台释放客机, 监听端口和双板地址, 然后才能单独起进程或重配 PL.
        self.stop_desk()
        self.run(STOP)

    def deploy(self, hp=False):
        files = [BUILD/'board'/x for x in ('load.sh','probe','probe.rom','ao486','dos.img','ddr','ddr.rom',
                                          'bochs_legacy','vgabios-lgpl')]
        kind = 'hp' if hp else 'pc'
        image = BUILD/kind/(kind+'.bin.swap')
        scratch = BUILD/'board/scratch.img'
        if any(not f.is_file() for f in files+[scratch,image]):
            raise SystemExit(f"缺少运行文件, 先执行 make {kind} runtime 或解压完整发行包")
        self.run(f'mkdir -p {HOME}')
        self.stop()
        self.copy(*files)
        self.copy(image, name='pc.bin.swap')
        self.copy(scratch, keep=True)
        # 有些 ZIP 解压工具不保留执行位. 在板上把这几个文件的权限补齐.
        self.run(f'cd {HOME} && chmod u+x ao486 probe ddr load.sh')
        self.program()

    def program(self):
        self.stop()
        log = '/dev/shm/ao486/program'
        script = f'sh -c {shlex.quote(PROGRAM)}\necho $? >{log}.done'
        self.run(f'cd {HOME} && rm -f {log}.done || exit 1\n'
                 f'nohup sh -c {shlex.quote(script)} '
                 f'>{log}.log 2>&1 </dev/null &')
        for _ in range(25):
            time.sleep(1)
            result = self.run(f'test -s {log}.done && cat {log}.done {log}.log', False)
            if result:
                code, _, msg = result.partition('\n')
                if code != '0':
                    raise SystemExit(msg or '位流加载或自检失败')
                print(msg, end='')
                return
        detail = self.run(f'cat {log}.log', False)
        raise SystemExit(detail or "重配后网口未恢复, 可从 PS 串口查看 /dev/shm/ao486/program.log")

    def check(self):
        raw = self.run(f'cd {HOME} && {LOADED} && ./probe --info',False)
        if raw is None:
            raise SystemExit("没有读到本次开机匹配的位流和自检程序, 请先运行 deploy")
        return json.loads(raw)

    def probe(self, cache, ports=False, rows=False):
        self.check()
        self.stop()
        arg = '' if cache else ' --no-cache'
        test='--rows' if rows else '--ports' if ports else 'probe.rom'+arg
        print(self.run(f'cd {HOME} && flock -n /dev/shm/ao486/lock ./probe {test}'),end='')

    def pio(self, sectors, repeat):
        if sectors<16 or sectors>32768 or sectors%16 or not 1<=repeat<=9:
            raise SystemExit('扇区数要是 16 的倍数, 范围 16 到 32768, 测试 1 到 9 轮')
        if not self.check().get('ide_buffer'):
            raise SystemExit('需要带 IDE 缓冲的 HP0 位流和新版探针')
        self.stop()
        self.copy(BUILD/'board/pio',BUILD/'board/pio.rom')
        command=f'cd {HOME} && chmod u+x pio && flock -n /dev/shm/ao486/lock taskset -c 1 ./pio pio.rom {sectors} {repeat}'
        subprocess.run(self.ssh+[command],check=True)

    def ddr(self, ram, vbe_hp=False):
        if not 2 <= ram <= 128:
            raise SystemExit('直访测试范围是 2 到 128 MiB')
        if not self.check()['hp']:
            raise SystemExit('DDR 全地址测试需要先装入 HP0 位流')
        self.stop()
        option=' --vbe-hp' if vbe_hp else ''
        subprocess.run(self.ssh+[f'cd {HOME} && flock -n /dev/shm/ao486/lock taskset -c 1 ./ddr ddr.rom {ram}{option}'], check=True)

    def start(self, mode, ram=32, hdd=None, writeback=False, cache=True, ticks=0, history=None, port=None, vbe=False, vbe_hp=False, ide_buffer=True):
        if not 4 <= ram <= 224 or not 0 <= ticks <= 128:
            raise SystemExit("内存范围是 4 到 224 MiB, 定时器步长为 0 到 128")
        hw = self.check()
        if hw['hp'] and cache and ram>128:
            raise SystemExit('HP0 预留区只有 128 MiB, 更大的客机可加 --no-cache 走 ARM')
        command = ['./ao486', '--ram', str(ram), '--ticks', str(ticks)]
        if vbe_hp and (not hw['hp'] or not cache):
            raise SystemExit("显存直连需要 HP0 位流和缓存")
        if vbe or vbe_hp:
            self.vbe_rom()
            command += ['--vbe',VBE_ROM]
            if vbe_hp:
                command.append('--vbe-hp')
        if mode=='net' and port is None:
            port = 8086
        if port is not None:
            if not 1 <= port <= 65535:
                raise SystemExit('端口范围是 1 到 65535')
            command += ['--http',str(port)]
        if mode == 'dos':
            command += ['--fd','dos.img']
        elif mode in ('linux','net'):
            name = f'{mode}-{ram}.az7'
            if not (BUILD/name).is_file():
                raise SystemExit(f"缺少 {name}, 请先执行 make {mode} RAM={ram}")
            self.copy(BUILD/name)
            command += ['--linux',name]
        elif mode != 'disk' or not hdd:
            raise SystemExit("disk 需要 --hdd 指定板上的硬盘镜像")
        command += ['--hdd',hdd or 'scratch.img']
        if writeback:
            command.append('--writeback')
        if not cache:
            command.append('--no-cache')
        if not ide_buffer:
            command.append('--no-ide-buffer')
        if history:
            command += ['--history',history]
        if self.run(f'cd {HOME} && test -s {shlex.quote(hdd or "scratch.img")}',False) is None:
            raise SystemExit("找不到指定的硬盘镜像")
        self.stop()
        script = f'''cd {HOME} || exit 1
d=/dev/shm/ao486
rm -f "$d/status"
nohup taskset -c 1 {shlex.join(command)} >"$d/com1" 2>"$d/log" </dev/null &
pid=$!
for i in $(seq 1 100); do
    if ! kill -0 "$pid" 2>/dev/null; then cat "$d/log" >&2; exit 1; fi
    if test -s "$d/status"; then cat "$d/status"; exit 0; fi
    sleep .05
done
exit 1'''
        return self.run(script)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board',default=os.environ.get('Z7_BOARD','root@z7lite'))
    sub = p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('deploy').add_argument('--hp', action='store_true', help='装入直访预留 DDR 的版本')
    for cmd in ['program','stop','info']:
        sub.add_parser(cmd)
    probe=sub.add_parser('probe').add_mutually_exclusive_group()
    probe.add_argument('--no-cache',action='store_true')
    probe.add_argument('--ports',action='store_true',help='暂停 PL 核, 让 ARM 通过 GP0 检查 PL 实验端口')
    probe.add_argument('--rows',action='store_true',help='暂停 PL 核, 通过 GP0 逐点核对硬件分形')
    pio=sub.add_parser('pio',help='在同一位流上交替开启和关闭 IDE 扇区缓冲')
    pio.add_argument('--sectors',type=int,default=4096)
    pio.add_argument('--repeat',type=int,default=3)
    ddr=sub.add_parser('ddr')
    ddr.add_argument('--ram', type=int, default=128)
    ddr.add_argument('--vbe-hp',action='store_true',help='再验证直连的 8 MiB 显存和原有内存互不影响')
    for cmd in ['dos','linux','net','disk']:
        m = sub.add_parser(cmd)
        if cmd in ('net','disk'):
            m.add_argument('--port', type=int, help='挂载 NE2000 并转发到客机 HTTP, net 默认使用 8086')
        m.add_argument('--hdd',help='板上路径, 相对路径从 /opt/ao486 算起')
        m.add_argument('--ram',type=int,default=32)
        m.add_argument('--ticks',type=int,default=0,help='0 跟随 ARM 实时时间, 1 到 128 固定每 16 次轮询的滴答数')
        m.add_argument('--history',help='板上保留分页访存日志的路径前缀')
        m.add_argument('--writeback',action='store_true')
        m.add_argument('--no-cache',action='store_true')
        m.add_argument('--no-ide-buffer',action='store_true',help='连续读 IDE 也逐次交给 PS')
        m.add_argument('--vbe-hp',action='store_true',help='启用 VBE 并通过 HP0 直连 8 MiB 显存')
        m.add_argument('--vbe',action='store_true',help='使用扩展显卡 BIOS 和 8 MiB 显存')
    a = p.parse_args()
    board = Board(a.board)
    if a.cmd == 'deploy':
        board.deploy(a.hp)
    elif a.cmd == 'info':
        print(json.dumps(board.check()))
    elif a.cmd in ('program','stop'):
        getattr(board,a.cmd)()
    elif a.cmd == 'probe':
        board.probe(not a.no_cache,a.ports,a.rows)
    elif a.cmd == 'pio':
        board.pio(a.sectors,a.repeat)
    elif a.cmd == 'ddr':
        board.ddr(a.ram,a.vbe_hp)
    else:
        print(board.start(a.cmd,a.ram,a.hdd,a.writeback,not a.no_cache,a.ticks,a.history,
                          getattr(a,'port',None),a.vbe,a.vbe_hp,not a.no_ide_buffer),end='')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"{exc.cmd[0]} 退出码 {exc.returncode}") from None
