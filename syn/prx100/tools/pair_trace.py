"""只记录两块开发板上两条 HTTP 路径的往返, 从实线数据独立重建本轮输入和输出."""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import select
import shlex
import struct
import subprocess
import time

from check_pair import verify


# 只在 PS 板载口看这两台机器和两个端口, 不启用混杂模式, 不抓 SSH.
CAPTURE = """
import signal, subprocess, sys
p = subprocess.Popen(['tcpdump','-p','-n','-U','-s0','-i','eth0','-w','-',
    'tcp and host 192.0.2.70 and host 192.0.2.86 and (port 80 or port 8086)'])
try:
    sys.stdin.buffer.read(1)
finally:
    p.send_signal(signal.SIGINT)
    sys.exit(p.wait())
"""


@contextmanager
def capture(board, path):
    cmd = ["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=5", "--", board,
           "LC_ALL=C python3 -u -c "+shlex.quote(CAPTURE)]
    with path.open("wb") as dst, subprocess.Popen(cmd, stdout=dst, stdin=subprocess.PIPE,
                                                  stderr=subprocess.PIPE) as proc:
        try:
            if not select.select([proc.stderr],[],[],12)[0]:
                raise TimeoutError("PS 的 tcpdump 没有就绪")
            line=proc.stderr.readline()
            if b"listening on eth0" not in line:
                raise RuntimeError(line.decode(errors="replace"))
            yield
            time.sleep(.5)
        finally:
            proc.stdin.close()
            if proc.wait(timeout=15):
                raise RuntimeError(proc.stderr.read().decode(errors="replace"))
            print(proc.stderr.read().decode(errors="replace"),end="")


def batches(stream):
    hdr=stream.read(24)
    if len(hdr)!=24 or hdr[:4]!=b"\xd4\xc3\xb2\xa1" or struct.unpack_from("<I",hdr,20)[0]!=1:
        raise ValueError("不是 Z7 以太网接口的 pcap 文件")
    while record:=stream.read(16):
        _,_,saved,total=struct.unpack("<4I",record)
        if saved!=total or not 54<=saved<=65549:
            raise ValueError("记录的以太网帧长度不对")
        frame=stream.read(total)
        if len(frame)!=total or frame[12:14]!=b"\x08\x00" or frame[23]!=6:
            raise ValueError("不是完整的 IPv4 TCP 帧")
        ip=frame[14:14+int.from_bytes(frame[16:18],"big")]
        if int.from_bytes(ip[6:8],"big") & 0x3fff:
            raise ValueError("本演示没有处理 IP 分片")
        tcp=ip[(ip[0]&15)*4:]
        src,dst,seq=struct.unpack_from("!HHI",tcp)
        service=dst if dst in (80,8086) else src
        client=src if dst==service else dst
        request=dst==service
        if service not in (80,8086) or ip[12:20]!=(
                bytes([192,0,2,70,192,0,2,86]) if (service==80)==request else
                bytes([192,0,2,86,192,0,2,70])):
            raise ValueError("记录中出现了板间连接以外的流量")
        yield (service,client), request, seq, tcp[13]&2, tcp[(tcp[12]>>4)*4:]


class Direction:
    def __init__(self):
        self.start=None
        self.parts=[]

    def add(self,seq,syn,body):
        if syn:
            seq=(seq+1)&0xffffffff
            if self.start is not None and seq!=self.start:
                raise ValueError("本次记录中重复使用了同一对端口")
            self.start=seq
        if body:
            if self.start is None:
                raise ValueError("首包缺失")
            self.parts.append(((seq-self.start)&0xffffffff,body))

    def read(self):
        out=bytearray()
        # TCP 可以重传和乱序, 重复部分的内容必须相同.
        for off,data in sorted(self.parts):
            if off>len(out):
                raise ValueError("流量记录不完整")
            common=min(len(data),len(out)-off)
            if out[off:off+common]!=data[:common]:
                raise ValueError("重传时内容改变")
            out.extend(data[common:])
        return bytes(out)


def evidence(root, recheck=True):
    obj=json.loads((root/"pair.json").read_bytes())
    block=(root/"block.bin").read_bytes()
    if recheck:
        verify(obj,block)
    sessions={}
    with (root/"pair.pcap").open("rb") as f:
        for key,request,seq,syn,body in batches(f):
            # 上一轮建立就绪探测的 FIN 可能迟到, 它没有数据.
            if not syn and not body:
                continue
            if key not in sessions:
                sessions[key]=[Direction(),Direction()]
            sessions[key][int(request)].add(seq,syn,body)
    routes={80:[],8086:[]}
    for (port,_),(response,request) in sessions.items():
        uri=request.read().split(b" ",2)[1].decode("ascii")
        head,body=response.read().split(b"\r\n\r\n",1)
        if (not head.startswith(b"HTTP/1.0 200 OK\r\n") or
                f"Content-Length: {len(body)}".encode() not in head.split(b"\r\n")):
            raise ValueError(f"{uri} 的回复不完整")
        if uri!="/":
            routes[port].append((uri,body))
    for port,results in routes.items():
        if len(results)!=len(obj["inputs"])+1:
            raise ValueError(f"端口 {port} 的请求数不符")
        for ((uri,body),seed,row) in zip(results,obj["inputs"],obj["probes"]):
            if uri!=f"/probe/{seed:08x}" or json.loads(body)!=(row if port==80 else row["peer"]):
                raise ValueError(f"端口 {port} 的实线请求或回复和验收记录不同")
        seed=obj["inputs"][-1]
        uri,body=results[-1]
        if uri!=f"/block/{seed:08x}" or len(body)!=65536:
            raise ValueError("请求的二进制数据不对")
        if port==80:
            if body!=block:
                raise ValueError("PRX100 返回的数据和主机保存的不同")
        else:
            for i,(x,) in enumerate(struct.iter_unpack("<I",body)):
                if x!=(i*0x9e3779b9 ^ (i>>1) ^ seed)&0xffffffff:
                    raise ValueError(f"变换前第 {i} 个字有误")
    print(f"百兆口记录有 {len(sessions)} 条 TCP 连接, 两端每次回复和变换前后的数据块均吻合")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    evidence(p.parse_args().folder)
