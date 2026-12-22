#!/bin/bash
# 从解压后的双板包重新造启动盘. 编译只动临时目录, 原来的盘留到最后逐字节比较.
set -euo pipefail
orig=$(cd "$(dirname "$0")/../../.." && pwd)
work=$(mktemp -d "${TMPDIR:-/var/tmp}/ao486-rebuild.XXXXXXXX")
cleanup() {
    if (( $? == 0 )); then rm -rf "$work"
    else echo "重建中断, 可到 $work 查看现场" >&2; fi
}
trap cleanup EXIT
p=syn/prx100
z=syn/z7lite
export PYTHONDONTWRITEBYTECODE=1 AO486_RELEASE=1 JOBS=${JOBS:-2}
unset KBUILD_BUILD_TIMESTAMP KBUILD_BUILD_VERSION SOURCE_DATE_EPOCH KCONFIG_NOTIMESTAMP
cd "$orig"
tar --exclude=__pycache__ -cf - "$p"/{Makefile,*.mk,boot,linux,net,tools} \
    "$z"/{Makefile,desk/examples,guest,tools} | tar -C "$work" -xf -
mkdir -p "$work/$p/build/linux" "$work/$z/build/lab"
cp "$p"/build/linux/{linux-5.15.180.tar.xz,busybox-1.37.0.tar.bz2,musl-1.2.5.tar.gz} "$work/$p/build/linux/"
cp -a "$z"/build/lab/src "$work/$z/build/lab/"
cd "$work"
# 第一次编内核时生成了内置的 /dev 和 /root, 后来改配置时沿用了它们.
# 让这三个条目保留第一次的时间, 内核版本串则用最后一次的时间.
relink() (
    cd "$1/linux-5.15.180"
    usr/gen_init_cpio -t "$2" usr/default_cpio_list >usr/initramfs_data.cpio
    export ARCH=x86 KBUILD_BUILD_USER=ao486 KBUILD_BUILD_HOST="$3"
    make -j"$JOBS" bzImage
    cp arch/x86/boot/bzImage ..
)
(
    export KBUILD_BUILD_TIMESTAMP='Tue Dec 22 03:34:31 CST 2026' KBUILD_BUILD_VERSION=2
    make -C "$p" linux
    relink "$p/build/linux" 1797868742 prx100
)
(
    export KBUILD_BUILD_TIMESTAMP='Tue Dec 22 11:44:21 CST 2026' KBUILD_BUILD_VERSION=3
    make -C "$z" build/net/bzImage
    relink "$z/build/net" 1797880015 z7lite
)
make -C "$p" wire-linux
make -C "$z" build/initramfs.cpio.gz build/net/initramfs.cpio.gz lab

# -t 只管目录和设备节点. 普通文件的时间要在打包前单独还原, 联网盘用了早上编好的 BusyBox.
base=1797881686
network=1797911100
touch -d "@$base" "$p"/build/linux/{busybox-1.37.0/busybox,init} "$z"/build/init
touch -d "@$network" "$p"/build/wire/{init,pair} "$z"/build/net/{init,z7httpd}
repack() {
    local dst=$work/$1 list=$work/$2 epoch=$3
    (cd "$p/build/linux" && linux-5.15.180/usr/gen_init_cpio -t "$epoch" "$list") | gzip -9nc > "$dst/initramfs.cpio.gz"
}
repack "$p/build/linux" "$p/linux/files" "$base"
repack "$p/build/wire" "$p/build/wire/files" "$network"
repack "$z/build" "$z/build/files" "$base"
repack "$z/build/net" "$z/build/net/files" "$network"
# z7httpd 的时间刚拨回去, 比内核还早. 这里只封盘, 别让 make 顺手再编一遍覆盖时间.
rm -f "$z"/build/{linux,net}-{32,128}.az7
make -C "$z" -o build/initramfs.cpio.gz -o build/net/initramfs.cpio.gz \
    build/linux-{32,128}.az7 build/net-{32,128}.az7

for f in "$p"/build/{linux.img,{linux,wire}/{bzImage,initramfs.cpio.gz}} \
         "$z"/build/{initramfs.cpio.gz,net/{bzImage,initramfs.cpio.gz},lab.cpio.gz,{linux,net}-{32,128}.az7,lab-128.az7}; do
    cmp "$f" "$orig/$f"
    sha256sum "$f"
done
echo '双板 Linux 和 C 工作台从源码重建通过'
