#!/usr/bin/env python3
"""独立算出 Win95 定点渲染的颜色和步数. 对照主机 C 程序用的同一组测试向量."""
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys

PALETTE=bytes.fromhex('131941 21488f 0e91ab 6ee0d4 fff2b0 ff9950 ae365a 532579')


def render(left=-9589,top=-4213,step=22):
    data=bytearray()
    progress=[]
    steps=0
    for row in range(384):
        b=top+row*step
        for col in range(640):
            a=left+col*step
            x=y=0
            for n in range(768):
                r=x*x+y*y
                if r>67108864:
                    q=r//262144
                    stop,part=divmod(16*n-min(15,(q-256)*20//(q+224)),32)
                    for k in range(3):
                        c=PALETTE[(stop%8)*3+k]
                        nxt=PALETTE[((stop+1)%8)*3+k]
                        data.append(c+(nxt-c)*part//32)
                    steps+=n
                    break
                x,y=(x*x-y*y)//4096+a,x*y//2048+b
            else:
                data.extend(b'\x09\x16\x27')
                steps+=768
        if row%16==15:
            progress.append(steps)
    return data,progress


if __name__=='__main__':
    pixels,steps=render()
    for program in sys.argv[1:]:
        proc=subprocess.run([program],capture_output=True,check=True)
        if pixels!=proc.stdout or steps!=list(map(int,proc.stderr.split())):
            raise ValueError(f'{program} 和 Python 的定点图像或累计迭代步数不符')
    result=dict(steps=steps,rgb=sha256(pixels).hexdigest())
    if result!=json.loads((Path(__file__).resolve().parents[1]/'desk/mandel.json').read_bytes()):
        raise ValueError('管理台的步数或颜色摘要不对')
    print('Mandelbrot',steps,sha256(pixels).hexdigest())
