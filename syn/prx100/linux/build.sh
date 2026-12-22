#!/bin/bash
# 在 Debian x86_64 主机上构建可选的 i486 Linux 验收盘. 不改主机的编译器和系统目录.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
. "$here/config.sh"
mkdir -p "$here/../build/linux"
cd "$here/../build/linux"
jobs=${JOBS:-2}
export KBUILD_BUILD_USER=ao486 KBUILD_BUILD_HOST=prx100

fetch_tarball() {
    local url=$1 sha256=$2 file=${1##*/}
    if [ ! -f "$file" ]; then
        curl -fLsS --retry 2 "$url" -o "$file.part"
        mv "$file.part" "$file"
    fi
    echo "$sha256  $file" | sha256sum -c -
    if [ ! -d "${file%.tar.*}" ]; then
        tar xf "$file"
    fi
}

fetch_tarball https://cdn.kernel.org/pub/linux/kernel/v5.x/linux-5.15.180.tar.xz \
    f51f68b8bbe60aca5e1ff3781f7e5d2ca6a31dd299c8446c39bf880bfff1cd39
fetch_tarball https://musl.libc.org/releases/musl-1.2.5.tar.gz \
    a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4
fetch_tarball https://busybox.net/downloads/busybox-1.37.0.tar.bz2 \
    3311dff32e746499f4df0d5df04d7eb396382d7e108bb9250e7b519b837043a4

(
    cd linux-5.15.180
    configure_kernel
    make ARCH=x86 -j"$jobs" bzImage
    cp arch/x86/boot/bzImage ..
)

# 用主机 GCC 的 32 位后端和独立的 musl, 避免链接进只支持 i686 的主机库.
cat > gcc32 <<'END'
#!/bin/sh
exec gcc -m32 -march=i486 "$@"
END
chmod +x gcc32
prefix=$PWD/output
(
    cd musl-1.2.5
    CC="$PWD/../gcc32" CFLAGS="-Os -march=i486" ./configure --disable-shared \
        --target=i486-linux-musl --prefix="$prefix"
    make -j"$jobs" AR=ar RANLIB=ranlib
    make AR=ar RANLIB=ranlib install
)
# Debian 的 crtbeginS 和 libgcc 含 486 不认识的 ENDBR32. 这个纯 C 程序直接走 musl 的启动代码.
./gcc32 -Os -ffreestanding -fcf-protection=none -c "$here/div64.c" -o div64.o
ar rcs "$prefix/lib/div64.a" div64.o
sed -i -e 's/^-dynamic-linker /-m elf_i386 -dynamic-linker /' \
       -e 's/ *crtbeginS.o%s//' -e 's/crtendS.o%s *//' \
       -e "s|^libgcc.a%s .*|$prefix/lib/div64.a|" "$prefix/lib/musl-gcc.specs"
ln -sfn /usr/include/linux /usr/include/asm-generic /usr/include/"$(gcc -print-multiarch)"/asm "$prefix/include/"
(
    cd busybox-1.37.0
    configure_busybox
    # 只有核对双板发布包时才固定这行. 旧版 BusyBox 把本地时区也写进了程序.
    if [[ ${AO486_RELEASE:-} == 1 ]]; then
        sed -i 's/^#define AUTOCONF_TIMESTAMP .*/#define AUTOCONF_TIMESTAMP "2026-12-22 00:03:16 CST"/' include/autoconf.h
    fi
    rm -f busybox_unstripped busybox
    make -j"$jobs" CC="$prefix/bin/musl-gcc" LD="ld -m elf_i386"
)

if objdump -d busybox-1.37.0/busybox | grep -E '\b(endbr32|cmov[a-z]+|cmpxchg8b|sysenter)\b'; then
    echo "BusyBox 仍然含有 486 不支持的指令" >&2
    exit 1
fi
cp "$here/init" .
linux-5.15.180/usr/gen_init_cpio "$here/files" > initramfs.cpio
gzip -9nc initramfs.cpio > initramfs.cpio.gz
ls -lh bzImage initramfs.cpio.gz
