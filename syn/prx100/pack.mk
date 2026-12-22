# 这套测试用系统里的 liblz4.so.1 压缩测试页, 解压完全由 RTL 执行.
.PHONY: test-unpack
test-unpack: build/unpack/check
	build/unpack/check

build/unpack/check: pack/unpack.v sim/unpack.cpp
	mkdir -p build/unpack
	verilator --cc --exe --build --language 1364-2005 --top-module unpack4k -j 2 \
		--Mdir build/unpack -o check -LDFLAGS -l:liblz4.so.1 $< $(abspath sim/unpack.cpp)

.PHONY: test-packed-disk
test-packed-disk: build/packed-disk/check
	build/packed-disk/check

build/packed-disk/check: pack/packed_disk.v pack/unpack.v sim/packed_disk.cpp
	mkdir -p build/packed-disk
	verilator --cc --exe --build --language 1364-2005 --top-module packed_disk -j 2 \
		--Mdir build/packed-disk -o check -LDFLAGS -l:liblz4.so.1 $(filter %.v,$^) $(abspath sim/packed_disk.cpp)
