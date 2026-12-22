#!/bin/bash
# 在 Debian 13 上交叉编译只给本板用的 i386 系统模拟器. 源包和 armhf 依赖都放在 build 下.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
base=$root/build/tcg
out=$root/build/qemu-a9
mkdir -p "$out" "$base"/{sys,debs,lists/partial,src}
cd "$base"
export TMPDIR="$base"
version=10.0.13+ds-0+deb13u1
(
    cd src
    if [[ ! -f qemu_$version.dsc ]]; then
        apt-get source --download-only "qemu=1:$version"
    fi
    sha256sum -c - <<'SUM'
a426c892e5369058c3423816c8625bc8010bb5a58ece57261f62b64ee4d765ad  qemu_10.0.13+ds-0+deb13u1.dsc
da73c092f5684c551b0334d675eb16a3dec91e1edea94759cfb1102fa4a0364e  qemu_10.0.13+ds-0+deb13u1.debian.tar.xz
6a0888e806c2ffc0c5f0733e974f9aea55491950d3c47c98669c8b236dde59ae  qemu_10.0.13+ds.orig.tar.xz
SUM
)
if [[ ! -d qemu ]]; then
    dpkg-source --no-check -x "src/qemu_$version.dsc" qemu
fi

# 用单独的 apt 索引取交叉编译用的头文件和链接库. 主机上不需要切换架构.
if [[ ! -e sys/ready ]]; then
    mirror=${MIRROR:-https://deb.debian.org/debian}
    printf 'deb [arch=armhf] %s trixie main\n' "$mirror" >cross.list
    opts=(-o "Dir::Etc::sourcelist=$base/cross.list" -o Dir::Etc::sourceparts=-
          -o "Dir::State::lists=$base/lists" -o APT::Architecture=armhf
          -o APT::Architectures=armhf -o APT::Get::List-Cleanup=0 -o Acquire::Languages=none)
    (
        cd debs
        apt-get "${opts[@]}" update
        apt-get "${opts[@]}" download libgio-2.0-dev libglib2.0-0t64 libsysprof-capture-4-dev \
            libpcre2-dev libpcre2-8-0 libffi-dev libffi8 libpixman-1-dev libpixman-1-0 \
            zlib1g zlib1g-dev libslirp-dev libslirp0 libfdt-dev libfdt1 \
            libmount-dev libmount1 libblkid-dev libblkid1 libselinux1-dev libselinux1
        for f in *.deb; do dpkg-deb -x "$f" "$base/sys"; done
    )
    touch sys/ready
fi
sys=$base/sys
lib=$sys/usr/lib/arm-linux-gnueabihf
export PKG_CONFIG=/usr/bin/pkg-config PKG_CONFIG_SYSROOT_DIR="$sys"
export PKG_CONFIG_LIBDIR="$lib/pkgconfig:$sys/usr/share/pkgconfig"
cd qemu
# 参考上游 hw/display/vga-isa.c 的 vmstate_vga_isa, 让显卡能正确存取自己的那一段状态.
if ! grep -q vmstate_vga_isa hw/display/vga-isa.c; then
    patch -p1 --batch <"$root/tools/isa-vga.patch"
fi
# 只有显式加入 -device z7-io 时才去映射 GP0. 平常的快照和对照测试仍走原设备.
if ! grep -q 'z7io.c' hw/net/meson.build; then
    patch -p1 --batch <"$root/tools/z7io.patch"
fi
# 同一页里既有代码又有数据时, 不必每写一次数据就走完整的译码块失效流程.
if ! grep -q z7_data_only accel/tcg/tb-maint.c; then
    patch -p1 --batch <"$root/tools/tcg-code.patch"
fi
for name in z7io.h z7io.c; do
    cmp -s "$root/tools/$name" "hw/net/$name" || cp "$root/tools/$name" "hw/net/"
done
cat >configs/devices/i386-softmmu/z7.mak <<'CONF'
CONFIG_I440FX=y
CONFIG_ISAPC=y
CONFIG_FDC_ISA=y
CONFIG_NE2000_ISA=y
CONFIG_VGA_ISA=y
CONFIG_ISA_DEBUG=y
CONF
mkdir -p armhf
cd armhf
../configure --prefix=/usr --without-default-features --without-default-devices \
    --disable-werror --disable-docs --disable-install-blobs --disable-download \
    --enable-system --enable-tcg --enable-pixman --enable-slirp --enable-vnc \
    --disable-tools --disable-guest-agent --disable-debug-info --enable-fdt=system \
    --cross-prefix=arm-linux-gnueabihf- --target-list=i386-softmmu --with-devices-i386=z7 \
    --extra-cflags="-O3 -mcpu=cortex-a9 -mfpu=neon-vfpv3 -ffile-prefix-map=$base=. -I$sys/usr/include -I$sys/usr/include/arm-linux-gnueabihf" \
    --extra-ldflags="-L$lib -Wl,-rpath-link,$lib"
# Meson 把交叉编译库的绝对路径写入了运行时搜索路径. 板上用系统库, 保留链接时的 -rpath-link 即可.
python3 - "$lib" <<'PY'
from pathlib import Path
import sys
p=Path("build.ninja")
s=p.read_text()
p.write_text(s.replace(" -Wl,-rpath,"+sys.argv[1]+" ", " "))
PY
ninja -j "${JOBS:-2}" qemu-system-i386
if arm-linux-gnueabihf-readelf -d qemu-system-i386 | grep -E '\((RUNPATH|RPATH)\)'; then
    echo "ARM 程序里还有编译机的库路径" >&2
    exit 1
fi
arm-linux-gnueabihf-strip -o "$out/qemu-system-i386" qemu-system-i386
sha256sum "$out/qemu-system-i386"
