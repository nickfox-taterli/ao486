#!/bin/sh
# 在板上运行. Linux 继续跑, 只换掉 PL, 下次冷启动仍用 SD 上的工程.
set -eu
bin=${1:?请传已经换好字节序的 .bin.swap}
test -s "$bin"
m=/sys/class/fpga_manager/fpga0
test -w "$m/firmware"
install -D -m 644 "$bin" /lib/firmware/ao486-z7.bin
# 原工程的两个 UART 在重配后就没了, 让内核先停掉对它们的访问.
for dev in 43c00000.uart 43c01000.uart; do
    d=/sys/bus/platform/drivers/liteuart
    if [ -L "$d/$dev" ]; then echo "$dev" > "$d/unbind"; fi
done
echo 0 > "$m/flags"
echo ao486-z7.bin > "$m/firmware"
cat "$m/state"
