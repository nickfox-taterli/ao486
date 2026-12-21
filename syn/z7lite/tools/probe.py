#!/usr/bin/env python3
"""在板上测量 GP0 数据通路和 PL 时钟, 只搭配 probe 位流使用."""
import mmap
import os
import time

fd = os.open('/dev/mem', os.O_RDWR | os.O_SYNC)
regs = memoryview(mmap.mmap(fd, 4096, offset=0x43c10000)).cast("I")
if regs[0] != 0x5a374750:
    raise SystemExit(f"请先装入 probe, 当前 ID 为 {regs[0]:08x}")

start = time.monotonic()
a = regs[2]
for i in range(65536):
    value = (i * 2654435761) & 0xffffffff
    regs[1] = value
    if regs[1] != value:
        raise SystemExit(f"GP0 回读失败, i={i}")
time.sleep(0.25)
ticks = (regs[2] - a) & 0xffffffff
elapsed = time.monotonic() - start
print(f"GP0 PASS words=65536 ticks={ticks} elapsed={elapsed:.6f} clk={ticks/elapsed/1e6:.3f} MHz")
