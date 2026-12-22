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

.PHONY: packed-bit program-packed audit-packed test-packed
packed-bit: build/packed/prx100.bit
build/packed/prx100.bit: build.tcl board.xdc $(BOOT_ROM) $(wildcard net/*.v net/*.tcl net/*.xdc pack/*.v rtl/*.v pc/*.v ../../rtl/soc/*/*.v) \
		../../rtl/soc/vga/vga_font.bin $(MIG) build/ao486.dcp
	mkdir -p build/packed
	$(BATCH) -log packed/build.log -source ../build.tcl -tclargs packed

program-packed: build/packed/prx100.bit
	openFPGALoader -c digilent $(if $(SERIAL),--ftdi-serial $(SERIAL)) --freq 15000000 $<

audit-packed: build/packed/prx100.bit
	cd build/packed && TMPDIR=$$PWD $(VIVADO) -mode batch -nojournal -notrace -log audit.log -source ../../audit.tcl
	python3 tools/check_reports.py build/packed --divider $(PC_DIV)

PACK_DEFS = -DPRX_PACKED -DPRX_ETHERNET $(PC_DEFS)
.PHONY: test-net-load
test-net-load:
	mkdir -p build
	iverilog -g2012 -DPRX_PACKED -s net_load_tb -o build/load_tb sim/net_load_tb.sv \
		net/adapter.v net/packet_ram.v net/ne2000.v net/mac.v pack/net_load.v
	vvp build/load_tb

test-packed: test-unpack test-packed-disk test-net-load
	PYTHONPATH=tools python3 -S sim/test_packed.py
	iverilog -g2012 -s disk_engine_tb -Pdisk_engine_tb.LINE_BITS=28 -o build/wide_tb pc/disk_engine.v sim/disk_engine_tb.v
	vvp build/wide_tb
	iverilog -g2005 -i -tnull -s prx100 $(PACK_DEFS) $(PC_RTL) rtl/*.v net/*.v pack/*.v
	verilator --lint-only --language 1364-2005 --top-module pc $(PACK_DEFS) $(PC_RTL) pack/*.v

build/pack-sim/pc_sim: $(PC_RTL) $(CORE_FILES) build/clock sim/pc_sim.cpp pack/packed_disk.v pack/unpack.v
	mkdir -p build/pack-sim
	verilator --cc --exe --build --language 1364-2005 --top-module pc -j 1 \
		--Mdir build/pack-sim -o pc_sim -GSYS_HZ=$(PC_HZ) -DPRX_PACKED $(PC_DEFS) \
		$(PC_RTL) pack/*.v $(abspath sim/pc_sim.cpp)

.PHONY: sim-packed check-packed
sim-packed: build/pack-sim/pc_sim build/pack.img
	python3 -S tools/check_packed.py --sim $(PC_HZ)

check-packed: build/pack.img
	python3 tools/check_packed.py $(JTAG)
