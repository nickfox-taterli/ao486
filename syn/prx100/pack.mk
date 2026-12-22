# 这套测试用系统里的 liblz4.so.1 压缩测试页, 解压完全由 RTL 执行.
.PHONY: test-unpack
test-unpack: build/unpack/check
	build/unpack/check

build/unpack/check: pack/unpack.v sim/unpack.cpp
	mkdir -p build/unpack
	verilator --cc --exe --build --language 1364-2005 --top-module unpack4k -j 2 \
		--Mdir build/unpack -o check -LDFLAGS -l:liblz4.so.1 $< $(abspath sim/unpack.cpp)
