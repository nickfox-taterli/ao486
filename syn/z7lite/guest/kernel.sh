#!/bin/bash
# 另建一棵内核树, PRX100 的精简内核和启动参数照原样保留.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
base="$here/../prx100/build/linux"
tarball="$base/linux-5.15.180.tar.xz"
if ! test -f "$base/output/bin/musl-gcc" || ! test -f "$tarball"; then
    make -C "$here/../prx100" linux
fi
echo "f51f68b8bbe60aca5e1ff3781f7e5d2ca6a31dd299c8446c39bf880bfff1cd39  $tarball" | sha256sum -c -
mkdir -p "$here/build/net"
cd "$here/build/net"
if ! test -f linux-5.15.180/Makefile; then tar xf "$tarball"; fi
cd linux-5.15.180
# 两板的 Linux 共用这个驱动. 每次从指定版本取干净的文件, 重跑构建也不用手动退补丁.
driver=drivers/net/ethernet/8390/lib8390.c
result="e06aeeaae71cc5cd5edc56dcf19972397c880d2daa35db04d9ede4f315c17522  $driver"
if ! echo "$result" | sha256sum -c --status; then
    if ! echo "b457ef5787997e5c1a05499983031acc7df31ca01be433a8ff32533a00df841d  $driver" | sha256sum -c --status; then
        tar xJOf "$tarball" "linux-5.15.180/$driver" > "$driver"
    fi
    patch --batch -p1 < "$here/guest/8390-ack.patch"
    echo "$result" | sha256sum -c -
fi
export KBUILD_BUILD_USER=ao486 KBUILD_BUILD_HOST=z7lite ARCH=x86
cp "$base/linux-5.15.180/.config" .config
scripts/config -e COMPAT_32BIT_TIME -e NET -e INET -e PACKET -e UNIX -e NETDEVICES -e ETHERNET -e NET_VENDOR_NATSEMI -e NET_VENDOR_8390 \
               -e NE2000 -e X86_IOPL_IOPERM -d IPV6 -d WLAN -d WIRELESS -d NETFILTER -d NET_SCHED
make olddefconfig
# 只留一块 ISA 网卡. 不启用 DHCP, IP 地址由客机里的小程序配置.
for opt in $(sed -n '/^CONFIG_NET_VENDOR_.*=y$/s/=y//p' .config); do
    if test "$opt" != CONFIG_NET_VENDOR_8390 && test "$opt" != CONFIG_NET_VENDOR_NATSEMI; then scripts/config -d "${opt#CONFIG_}"; fi
done
scripts/config -d NET_CORE -d PHYLIB -d PHYLINK -d MDIO_DEVICE -d FDDI -d PPP -d SLIP -d WIRELESS -d WLAN
make olddefconfig
for opt in M486SX MATH_EMULATION COMPAT_32BIT_TIME INET NE2000 X86_IOPL_IOPERM; do
    grep -q "^CONFIG_${opt}=y$" .config || { echo "内核缺少 $opt" >&2; exit 1; }
done
make -j"${JOBS:-2}" bzImage
cp arch/x86/boot/bzImage ..
