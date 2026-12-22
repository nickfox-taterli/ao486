#!/bin/bash
# 交叉编出能在 486SX 上运行的 TinyCC. 这个目录和原来的 Linux 启动盘分开, 不改变启动对测.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
linux="$here/../prx100/build/linux"
d="$here/build/lab"
cc="$linux/output/bin/musl-gcc"
test -x "$cc" || { echo "请先 make linux" >&2; exit 1; }
mkdir -p "$d/src"
cd "$d"
export LC_ALL=C SOURCE_DATE_EPOCH=1600000000
t=tcc_0.9.27+git20200814.62c30a4a
(
    cd src
    for f in "$t-2.dsc" "$t-2.debian.tar.xz" "$t.orig.tar.bz2"; do
        if [[ ! -s "$f" ]]; then
            curl -fLsS --retry 3 "https://deb.debian.org/debian/pool/main/t/tcc/$f" -o "$f.part"
            mv "$f.part" "$f"
        fi
    done
    sha256sum -c - <<SUM
3f871b69b58b5112c825bb6673796c64c1ab23570406b21440feea679724fd79  $t-2.debian.tar.xz
28d62ad132eb6d1d424dfc51b5832e4a186810cf99472620867046690de6a99f  $t-2.dsc
d63c113bcdd657f51c8ee197a0b0a24203603313e19a52b5f678d40ab7f5df35  $t.orig.tar.bz2
SUM
)
if [[ ! -d tcc ]]; then dpkg-source --no-check -x "src/$t-2.dsc" tcc; fi
# 主机默认的 PIE 版本会让 32 位静态程序在启动时掉进没填好的 PLT. 客机单独用固定地址的 musl.
if [[ ! -e libc/ready ]]; then
    echo "a9a118bbe84d8764da0ea0d28b3ab3fae8477fc7e4085d90102b8596fc7c75e4  $linux/musl-1.2.5.tar.gz" | sha256sum -c -
    tar -xzf "$linux/musl-1.2.5.tar.gz"
    (
        cd musl-1.2.5
        CC="$linux/gcc32" CFLAGS="-Os -march=i486 -fcf-protection=none -fno-pie -fno-pic" \
            ./configure --disable-shared --target=i486-linux-musl --prefix="$d/libc"
        make -s -j "${JOBS:-2}" AR=ar RANLIB=ranlib
        make -s AR=ar RANLIB=ranlib install
    )
    touch libc/ready
fi

if [[ ! -e compiler ]] || [[ "$here/tools/build_lab.sh" -nt compiler ]]; then
    (
        cd tcc
        cat > config.h <<'CFG'
#define TCC_VERSION "0.9.27"
#define CONFIG_TCCDIR "/lib/tcc"
#define CONFIG_TCC_STATIC 1
#define CONFIG_TCC_CRTPREFIX "/lib"
#define CONFIG_TCC_LIBPATHS "/lib"
#define CONFIG_TCC_SYSINCLUDEPATHS "{B}/include:/include"
#define TCC_TARGET_I386 1
#define TCC_MUSL 1
#define ONE_SOURCE 1
CFG
        opts=(-Os -m32 -march=i486 -fno-stack-protector -fno-strict-aliasing -fcf-protection=none
              -fno-pie -no-pie -static -I. "-ffile-prefix-map=$here=.")
        "$cc" "${opts[@]}" -s tcc.c -o ../tcc486
        "$cc" "${opts[@]}" -c lib/libtcc1.c lib/alloca86.S lib/alloca86-bt.S
        ar rcs ../libtcc1.a libtcc1.o alloca86.o alloca86-bt.o
    )
    touch compiler
fi
cp tcc/debian/copyright tcc-copyright
cp tcc/COPYING tcc-COPYING
cp musl-1.2.5/COPYRIGHT musl-COPYRIGHT
# 给每份库和头文件固定日期, 换目录重新编出的启动盘也能直接核对.
root=$(mktemp -d "$d/stage.XXXXXXXX")
trap 'rm -rf "$root"' EXIT
mkdir -p "$root"/{lib/tcc,bin}
cp -r libc/include "$root/"
cp -r tcc/include "$root/lib/tcc/"
cp libc/lib/{crt1.o,crti.o,crtn.o,libc.a,libm.a,libpthread.a,libdl.a,librt.a} "$root/lib/"
ar rcs "$root/lib/libc.a" "$linux/div64.o"
cp libtcc1.a "$root/lib/tcc/"
cp tcc486 "$root/bin/tcc"
cp "$linux/busybox-1.37.0/busybox" "$root/bin/"
# 编译器和客机收件程序都只运行在 Linux 486 里面.
"$cc" -march=i486 -Os -fno-stack-protector -fcf-protection=none -static -s -Wall -Wextra -Werror \
    "$here/guest/lab.c" -o "$root/bin/lab"
sed -e 's/hostname prx100/hostname z7lite/' -e '/^export PS1=/i /bin/lab \&' "$here/../prx100/linux/init" >"$root/init"
chmod +x "$root/init"
cp "$here/desk/examples/queens.c" "$root/queens.c"
find "$root" -exec touch -d "@$SOURCE_DATE_EPOCH" {} +
(
    cd "$root"
    sed -e '/^file /d' "$here/../prx100/linux/files"
    find include lib -type d | sort | awk '{print "dir /"$1" 755 0 0"}'
    find . -type f | sort | while read -r file; do
        mode=644
        if [[ "$file" == ./bin/* || "$file" == ./init ]]; then mode=755; fi
        echo "file ${file#.} $file $mode 0 0"
    done
) >files
(
    cd "$root"
    "$linux/linux-5.15.180/usr/gen_init_cpio" -t "$SOURCE_DATE_EPOCH" "$d/files"
) | gzip -9nc >"$d/../lab.cpio.gz.tmp"
mv ../lab.cpio.gz.tmp ../lab.cpio.gz
sha256sum ../lab.cpio.gz
