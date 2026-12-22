#!/usr/bin/env python3
"""独立计算 Win95 协同程序换景后的七个视口. 校验记录放在 sim/views.json."""
from mandel import render
from hashlib import sha256
from pathlib import Path
import argparse
import json
import subprocess


def reference(native):
    if native:
        out=subprocess.run([native],capture_output=True,check=True)
        coords=iter(out.stderr.splitlines())
        frames=iter(out.stdout[i:i+640*384*3] for i in range(0,len(out.stdout),640*384*3))
    # 第一次放大后向右挪四分之一屏, 退回一级, 最后回到全图再以中心为准放大.
    for key,a,b,step in (
        ('Digit1',-3046-320,540-192,1),
        ('ArrowRight',-3046+160-320,540-192,1),
        ('Backspace',-3046-640,540-384,2),
        ('Digit2',-7148-320,-192,1),
        ('Digit3',-480-320,3540-192,1),
        ('Home',-9589,-4213,22),
        ('Enter',-9589+320*11,-4213+192*11,11)):
        if native:
            x,y,n,total=map(int,next(coords).split())
            if (x,y,n)!=(a,b,step):
                raise ValueError('客机视口范围不对')
            pixels=next(frames)
        else:
            pixels,steps=render(a,b,step)
            total=steps[-1]
        row=dict(key=key,left=a,top=b,step=step,steps=total,rgb=sha256(pixels).hexdigest())
        print(key,row['steps'],row['rgb'],flush=True)
        yield row


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path)
    p.add_argument('--native',type=Path,help='用客机和 ARM 的实现对照独立参考值')
    a=p.parse_args()
    rows=list(reference(a.native))
    if a.out:
        a.out.write_text(json.dumps(rows,indent=2)+'\n')
    elif rows!=json.loads(Path(__file__).with_suffix('.json').read_bytes()):
        raise SystemExit('换景后的步数或像素不对')
