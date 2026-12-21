#!/usr/bin/env python3
"""读 PRX100 网卡状态, 或在停机时让下载器代替驱动和本机网口互发数据."""
import argparse
import json
import os
from pathlib import Path
import socket
import struct
import time
import zlib

from board import Board

MAC = bytes.fromhex('024860010001')
TYPE = 0x88b5
# 有些 Python 没导出这两个 Linux 常量, 数值来自 socket.h 和 if_packet.h.
SOL_PACKET = getattr(socket,'SOL_PACKET',263)
PACKET_QDISC_BYPASS = getattr(socket,'PACKET_QDISC_BYPASS',20)


def info(b):
    phy, stats, regs = [int.from_bytes(v,'little') for v in b.batch([b.packet(3,n) for n in (11,12,13)])]
    if phy>>112!=0x4e45 or stats>>120!=0x83:
        raise RuntimeError('请下载带网卡的位流')
    mode = (phy>>64)&65535
    flags = (phy>>8)&255
    d = dict(phy=f'{(phy>>80)&0xffffffff:08x}', status=f'{mode:04x}', present=flags&1,
             calibrated=(flags>>1)&1, irq=(flags>>2)&1, enabled=(flags>>3)&1,
             link=int(bool(mode&0x400 and flags&1)), mbps=[10,100,1000,0][mode>>14],
             full=int(bool(mode&0x2000)), mac=((regs>>80)&0xffffffffffff).to_bytes(6,'little').hex(':'),
             good=(phy>>48)&65535, bad=(phy>>32)&65535, overrun=(phy>>16)&65535,
             state=(stats>>112)&15)
    for i,k in enumerate(('rx','tx','missed','filtered','read','write','irq_count')):
        d[k] = stats>>(i*16)&65535
    for i,k in enumerate(('cmd','tsr','isr','imr','rcr','tcr','current','boundary','start','stop')):
        d[k] = regs>>(i*8)&255
    return d


class Driver:
    def __init__(self,b):
        self.b = b

    def put(self,*pairs):
        self.b.registers([(0x400+index,byte) for index,byte in pairs])

    def get(self, index, n=1):
        data = bytearray()
        # 每次读端口先打一拍, 到下一次访问管理口时才拿同步 RAM 的输出.
        once = [self.b.packet(4,0x400+index,(0x100).to_bytes(16,'little')), self.b.packet(3,11)]
        for off in range(0,n,48):
            data.extend(r[0] for r in self.b.batch(once*min(n-off,48))[1::2])
        return bytes(data)

    def dma(self,addr,n,write=False):
        self.put((8,addr&255),(9,addr>>8),(10,n&255),(11,n>>8),(0,0x12 if write else 0x0a))

    def prepare(self):
        self.b.register(0,0)
        self.b.register(0,0x2011)
        self.get(31)
        self.put((0,0x21),(14,0x49))
        self.dma(0,32)
        prom = self.get(16,32)
        if prom[::2]!=MAC+bytes(8)+b'WW' or prom[1::2]!=prom[::2]:
            raise RuntimeError(f'PROM 回读有误, {prom.hex()}')
        self.put((0,0x21),(1,0x4c),(2,0x80),(3,0x7e),(0,0x61),(7,0x7f),
                 (0,0x22),(7,0x7f),(12,0),(13,0),(15,0x1b))
        self.page = 0x7f
        print('PROM 和网卡初始化通过', MAC.hex(':'),flush=True)

    def wait(self,bit):
        deadline = time.monotonic()+3
        while time.monotonic()<deadline:
            d = info(self.b)
            if d['isr']&0x18:
                raise IOError(f'收发错误, {d}')
            if d['isr']&bit and d['irq']:
                self.put((7,bit))
                return
            time.sleep(.002)
        raise TimeoutError(f'等待 ISR {bit} 超时, {d}')

    def send(self, data):
        self.dma(0x4000,len(data),True)
        self.put(*[(16,x) for x in data])
        self.put((7,0x40),(4,0x40),(5,len(data)&255),(6,len(data)>>8),(0,0x26))
        self.wait(2)

    def receive(self,expected,interrupt=True):
        if interrupt:
            self.wait(1)
        want = expected+struct.pack('<I',zlib.crc32(expected))
        self.dma(self.page<<8,4+len(want))
        status,next_page,n = struct.unpack('<BBH',self.get(16,4))
        target = 0x4c+(self.page-0x4c+(len(want)+259)//256)%0x34
        if status!=1 or n!=len(want) or target!=next_page:
            raise IOError(f'包头不匹配, {status} {next_page} {n}')
        got = self.get(16,n)
        if got!=want:
            raise IOError(f'第 {next(i for i,(a,b) in enumerate(zip(got,want)) if a!=b)} 字节不同')
        self.page = target
        self.put((3,target-1 if target!=0x4c else 0x7f),(7,0x40))


def speed(b, name):
    tag = b.register(14)
    if tag>>16 != 0x4d44494f:
        raise RuntimeError('改速率只用于独立网口探针, 请先下载 make wire-probe 的位流')
    mode = ['auto','10','100','1000'].index(name)
    b.register(0,0)
    b.register(14,mode)
    if b.register(14) != (0x4d44494f<<16 | mode):
        raise IOError('自协商档位写入失败')
    # 换档时 PHY 的旧状态还会保留一阵. 先让三次写结束, 再等新速率连续稳定半秒.
    if (tag&3)!=mode:
        time.sleep(1)
    deadline=time.monotonic()+12
    started=None
    while time.monotonic()<deadline:
        d=info(b)
        if (d['phy']=='001cc915' and d['link'] and d['full'] and d['calibrated']
                and (not mode or d['mbps']==int(name))):
            if started is None:
                started=time.monotonic()
            if time.monotonic()-started>=.5:
                print(f"协商完成, {d['mbps']} Mb/s 全双工, PHY {d['phy']}, 状态 {d['status']}",flush=True)
                return
        else:
            started=None
        time.sleep(.05)
    raise TimeoutError(f'链路还没有按 {name} 协商成功, {d}')


def sample(b):
    if b.register(14)>>16 != 0x4d44494f:
        raise RuntimeError('帧头采样只用于独立网口探针')
    value = b.register(15)
    beats = (value>>96)&0xffff
    if not beats:
        print('还没有采到有效帧')
        return
    symbols = [(value>>(6*i))&63 for i in reversed(range(min(beats,16)))]
    data = ''.join(f'{x&15:x}' for x in symbols)
    steps = ''.join('1' if x&32 else '0' for x in symbols)
    errors = ''.join('1' if x&16 else '0' for x in symbols)
    print(f'第 {value>>112} 帧, 共 {beats} 拍, 高半字节 {data}, 拼接 {steps}, 错误 {errors}')


def transmit(sock, packet):
    # 一帧只交给网卡一次. 收不到或队列满都要报错, 重发会掩盖丢帧.
    sent = sock.send(packet)
    if sent != len(packet):
        raise IOError(f'主机只发出 {sent}/{len(packet)} 字节')


def check(b, device, rounds, bursts=0, direct=False):
    # 只在两台设备的地址间互发实验类型帧, 不用 ARP 或 DHCP.
    host = bytes.fromhex(Path('/sys/class/net',device,'address').read_text().strip().replace(':',''))
    kind = struct.pack('!H',TYPE)
    driver = Driver(b)
    driver.prepare()
    for _ in range(100):
        d = info(b)
        if d['link'] and d['full'] and d['calibrated']:
            break
        time.sleep(.1)
    else:
        raise RuntimeError(f'网口未就绪, {d}')
    print(json.dumps(d),flush=True)
    sizes = [1514,60,61,252,253,511,1024,127,14]
    with socket.socket(socket.AF_PACKET,socket.SOCK_RAW,socket.htons(TYPE)) as s:
        s.bind((device,TYPE))
        if direct:
            s.setsockopt(SOL_PACKET,PACKET_QDISC_BYPASS,1)
            print('测试帧直接交给主机网卡, 本机抓包可能只看到板卡发来的帧',flush=True)
        s.settimeout(3)
        for i in range(rounds):
            for n in sizes:
                packet = host+MAC+kind+os.urandom(n-14)
                driver.send(packet)
                received = s.recv(2048)
                expected = packet.ljust(60,b'\0')
                if received!=expected:
                    pos = next((k for k,(x,y) in enumerate(zip(received,expected)) if x!=y),
                               min(len(received),len(expected)))
                    raise IOError(f'第 {i+1} 轮发送帧不一致, 长度 {n}/{len(received)}, '
                                  f'偏移 {pos}, {received[pos:pos+12].hex()} 和 {expected[pos:pos+12].hex()}')
                packet = (MAC+host+kind+os.urandom(n-14)).ljust(60,b'\0')
                transmit(s,packet)
                try:
                    driver.receive(packet)
                except TimeoutError as err:
                    raise TimeoutError(f'第 {i+1} 轮, 主机向板卡发了 {len(packet)} 字节, {err}') from err
            print(f'第 {i+1} 轮通过, 共 {len(sizes)} 种帧长, 含前后两端的填充和接收 FCS',flush=True)
        # 一次把八个大包交给网卡. 等它收完才清一次中断, 然后连续读出环里的八个包.
        for i in range(bursts):
            packets = [MAC+host+kind+os.urandom(1500) for _ in range(8)]
            for packet in packets:
                transmit(s,packet)
            target = rounds*len(sizes) + 8*(i+1)
            deadline = time.monotonic()+2
            while info(b)['rx'] != target & 65535:
                if time.monotonic() > deadline:
                    raise TimeoutError(f'第 {i+1} 串没收齐, {info(b)}')
            driver.wait(1)
            for packet in packets:
                driver.receive(packet,interrupt=False)
        if bursts:
            print(f'{bursts} 串通过, 每串连续接收 8 个 1514 字节的帧, 只清一次中断')
        # 最后一包后面没有别的请求了, 再看一下有没有多发一帧.
        s.settimeout(.1)
        try:
            surplus = s.recv(2048)
        except socket.timeout:
            pass
        else:
            raise IOError(f'多收到一帧, {len(surplus)} 字节')
    final = info(b)
    print(json.dumps(final))
    if (final['tx']!=rounds*len(sizes) or final['rx']!=(final['tx']+bursts*8)&65535 or final['missed'] or
            final['irq_count']!=(2*final['tx']+bursts)&65535 or final['irq'] or
            final['bad']!=d['bad'] or final['overrun']!=d['overrun']):
        raise IOError('收发计数, 中断计数或丢包计数不对')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--serial')
    p.add_argument('--divisor',type=int,default=1)
    p.add_argument('--check',metavar='网口名',help='会停下 486, 需要本机有发以太网帧的权限')
    p.add_argument('--direct',action='store_true',help='主机并发传大文件时, 测试帧不经过本机排队规则')
    p.add_argument('--speed',choices=['auto','10','100','1000'],help='仅独立网口探针可选, 单位 Mb/s')
    p.add_argument('--sample',action='store_true',help='读独立网口探针锁住的帧头, 低速时每拍一个半字节')
    p.add_argument('--rounds',type=int,default=1)
    p.add_argument('--bursts',type=int,default=0,help='在互发后额外测多少串连续大包')
    args = p.parse_args()
    if args.direct and not args.check:
        p.error('--direct 只用于 --check')
    if not 1<=args.rounds<=7000 or not 0<=args.bursts<=7000:
        p.error('互发轮数范围是 1 到 7000, 连续大包串数是 0 到 7000')
    with Board(args.serial,args.divisor) as board:
        print(json.dumps(info(board)))
        if args.speed:
            speed(board,args.speed)
        if args.check:
            check(board,args.check,args.rounds,args.bursts,args.direct)
        if args.sample:
            sample(board)
