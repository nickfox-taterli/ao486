.DEFAULT_GOAL := bit
.DELETE_ON_ERROR:
VIVADO ?= /opt/xilinx/Vivado/2024.2/bin/vivado
PC_DIV ?= 20
export PC_DIV
PC_HZ = $(shell echo $$((1000000000 / $(PC_DIV))))
SERIAL ?=
RAM ?= 64
DEVICE ?= /dev/video0
MINGW_CC ?= i686-w64-mingw32-gcc
JTAG = $(if $(SERIAL),--serial $(SERIAL))
CHECK = $(JTAG) --device $(DEVICE)
BATCH = cd build && TMPDIR=$$PWD $(VIVADO) -mode batch -nojournal -notrace
MIG = build/ip/ddr3_intf/ddr3_intf.dcp
BOOT_ROM = $(addsuffix .hex,$(addprefix build/boot,$(shell seq -w 0 34)))

.PHONY: mig
mig: $(MIG)

$(MIG): ddr3.prj mig.tcl
	mkdir -p build/ip
	$(BATCH) -log mig.log -source ../mig.tcl
	test -s $@

.PHONY: test-hdmi
test-hdmi:
	mkdir -p build
	iverilog -g2012 -s hdmi_tb -o build/hdmi_tb rtl/hdmi.v sim/hdmi_tb.v
	vvp build/hdmi_tb

.PHONY: bit program
bit: build/prx100.bit

build/prx100.bit: build.tcl board.xdc $(BOOT_ROM) $(wildcard rtl/*.v pc/*.v ../../rtl/soc/*/*.v) \
		../../rtl/soc/vga/vga_font.bin $(MIG) build/ao486.dcp
	$(BATCH) -log build.log -source ../build.tcl

program: build/prx100.bit
	openFPGALoader -c digilent $(if $(SERIAL),--ftdi-serial $(SERIAL)) --freq 15000000 $<

.PHONY: test-ddr
test-ddr:
	mkdir -p build
	set -e; for half in 11 10.375 15.011; do \
		iverilog -g2012 -s ddr_bridge_tb -Pddr_bridge_tb.HALF=$$half -o build/ddr_tb rtl/ddr_bridge.v sim/ddr_bridge_tb.v; \
		vvp build/ddr_tb; \
	done

.PHONY: test-memory
test-memory:
	mkdir -p build
	iverilog -g2012 -s pc_memory_tb -o build/pc_memory_tb pc/pc_memory.v sim/pc_memory_tb.v
	vvp build/pc_memory_tb

.PHONY: prove-fifo test-fifo
YOSYS ?= yosys
prove-fifo:
	$(YOSYS) -c sim/fifo_equiv.tcl

test-fifo:
	mkdir -p build
	iverilog -g2012 -s fifo_tb -o build/fifo_tb ../../rtl/common/simple_fifo.v sim/fifo_tb.v
	vvp build/fifo_tb
	for spare in 0 1; do \
		iverilog -g2012 -s fifo_tb -Pfifo_tb.BITS=4 -Pfifo_tb.WIDTH=136 -Pfifo_tb.SPARE=$$spare \
			-o build/fifo_small ../../rtl/common/simple_fifo.v sim/fifo_tb.v && vvp build/fifo_small || exit 1; \
	done

CORE_FILES = $(wildcard ../../rtl/common/*.v ../../rtl/ao486/*.v ../../rtl/ao486/*/*.v)
.PHONY: core
core: build/ao486.dcp

build/ao486.dcp: core.tcl core.xdc $(CORE_FILES)
	mkdir -p build
	$(BATCH) -log core.log -source ../core.tcl
	test -s $@

.PHONY: test-io
test-io:
	mkdir -p build
	iverilog -g2012 -s pc_io_tb -o build/pc_io_tb pc/pc_io.v sim/pc_io_tb.v
	vvp build/pc_io_tb

.PHONY: test-keyboard
test-keyboard:
	mkdir -p build
	iverilog -g2012 -DAO486_PS2_BYTES -s keyboard_tb -o build/keyboard_tb \
		../../rtl/common/simple_fifo.v ../../rtl/soc/ps2/ps2.v pc/ps2_device.v pc/hid_set2.v pc/keyboard.v sim/keyboard_tb.v
	vvp build/keyboard_tb

.PHONY: test-disk
test-disk:
	mkdir -p build
	iverilog -g2012 -s disk_engine_tb -o build/disk_tb pc/disk_engine.v sim/disk_engine_tb.v
	vvp build/disk_tb

.PHONY: test-vga
test-vga:
	mkdir -p build
	iverilog -g2012 -DAO486_VIDEO -s vga_tb -o build/vga_tb \
		../../rtl/common/*.v ../../rtl/soc/vga/vga.v sim/vga_tb.v
	vvp build/vga_tb

.PHONY: test-pit
test-pit:
	mkdir -p build
	iverilog -g2012 -s pit_tb -o build/pit_tb ../../rtl/soc/pit/*.v sim/pit_tb.v
	vvp build/pit_tb

RTL = ../../rtl
PC_RTL = $(wildcard pc/*.v $(RTL)/common/*.v $(RTL)/ao486/memory/*.v $(RTL)/ao486/pipeline/*.v \
	$(addprefix $(RTL)/ao486/,ao486.v avalon_io.v exception.v global_regs.v) \
	$(addprefix $(RTL)/soc/,pic/*.v pit/*.v rtc/*.v ps2/*.v vga/*.v hdd/*.v floppy/*.v pc_dma/*.v))
PC_DEFS = -DAO486_TRACE -DAO486_FULL_IO -DAO486_WRITE_THROUGH -DAO486_PREFETCH_SPARE -DAO486_PS2_BYTES -DAO486_VIDEO -I$(RTL)/ao486

.PHONY: lint
lint:
	# 也编译一遍默认接口, 防止移植选项影响原版的核心和外设.
	iverilog -g2005 -tnull -s ao486 -s pit -s ps2 -s vga -I$(RTL)/ao486 $(filter-out pc/%,$(PC_RTL))
	iverilog -g2005 -tnull -s pc $(PC_DEFS) $(PC_RTL)
	iverilog -g2005 -i -tnull -s prx100 $(PC_DEFS) $(PC_RTL) rtl/*.v
	verilator --lint-only --language 1364-2005 --top-module pc $(PC_DEFS) $(PC_RTL)

.PHONY: sim
sim: build/sim/pc_sim

build/sim/pc_sim: $(PC_RTL) $(CORE_FILES) build/clock sim/pc_sim.cpp
	mkdir -p build/sim
	verilator --cc --exe --build --language 1364-2005 --top-module pc -j 2 \
		--Mdir build/sim -o pc_sim -GSYS_HZ=$(PC_HZ) $(PC_DEFS) $(PC_RTL) $(abspath sim/pc_sim.cpp)

.PHONY: sim-boot
CYCLES ?= 20000000
FLOPPY ?= ../../sd/fd_1_44m/fdboot.img
sim-boot: sim
	python3 tools/firmware.py $(PC_HZ) > build/init.cfg
	build/sim/pc_sim build/init.cfg $(FLOPPY) $(CYCLES)

.PHONY: sim-cache
sim-cache: sim build/cache.img
	python3 tools/firmware.py $(PC_HZ) > build/init.cfg
	build/sim/pc_sim build/init.cfg build/cache.img 16000000
	test "$$(cat build/console.log)" = ABBB

.PHONY: test-capture
test-capture:
	mkdir -p build
	iverilog -g2012 -s capture_tb -o build/capture_tb rtl/pixel_queue.v rtl/vga_capture.v sim/capture_tb.v
	vvp build/capture_tb

.PHONY: test-scanout
test-scanout:
	mkdir -p build
	iverilog -g2012 -s scanout_tb -o build/scanout_tb rtl/pixel_queue.v rtl/vga_capture.v \
		rtl/scanout.v rtl/ddr_mux.v ../../rtl/common/simple_fifo.v sim/scanout_tb.v
	vvp build/scanout_tb

.PHONY: test-host
test-host:
	PYTHONPATH=tools python3 sim/test_host.py

.PHONY: test-host-port
test-host-port:
	mkdir -p build
	iverilog -g2012 -s host_port_tb -o build/host_port_tb rtl/host_port.v sim/host_port_tb.v
	vvp build/host_port_tb

.PHONY: linux-loader
linux-loader: build/linux.img

build/bench.img: boot/bench.S
	mkdir -p build
	as --32 -o build/bench.o $<
	ld -m elf_i386 -Ttext 0x7c00 --oformat binary -o $@ build/bench.o
	test "$$(stat -c %s $@)" = 2048
	truncate -s 516096 $@

build/%.img: boot/%.S
	mkdir -p build
	as --32 -o build/$*.o $<
	ld -m elf_i386 -Ttext 0x7c00 --oformat binary -o $@ build/$*.o
	test "$$(stat -c %s $@)" = 512
	truncate -s 1474560 $@

.PHONY: check-board check-dos check-linux run-linux
check-board: build/check.img build/cache.img
	python3 tools/check_pc.py $(CHECK)

check-dos: build/dos.img
	python3 tools/check_os.py dos $(CHECK)

check-linux: linux-loader
	python3 tools/check_os.py linux --ram $(RAM) $(CHECK)

run-linux: linux-loader
	python3 tools/pcctl.py $(JTAG) boot --ram $(RAM) --kernel build/linux/bzImage \
		--initrd build/linux/initramfs.cpio.gz --verify

.PHONY: linux
linux: linux-loader
	bash linux/build.sh

.PHONY: win95-test
win95-test: build/prxtest.exe

build/prxtest.exe: win95/prxtest.c
	mkdir -p build
	$(MINGW_CC) -march=i486 -msoft-float -Wall -Wextra -Os -ffreestanding -fno-stack-protector \
		-nostdlib -mwindows -Wl,-e,_start,--major-subsystem-version,4,--minor-subsystem-version,0 \
		-Wl,--major-os-version,4,--minor-os-version,0,--disable-dynamicbase,--disable-nxcompat \
		-Wl,--no-insert-timestamp -s -o $@ $< -lkernel32 -luser32
	! objdump -d $@ | grep -E '\b(endbr32|cmov[a-z]+|cmpxchg8b|sysenter|xmm[0-9]+)\b'

.PHONY: FORCE test-autoboot
build/clock: FORCE
	mkdir -p build
	@echo $(PC_DIV) | cmp -s $@ - || echo $(PC_DIV) > $@

$(BOOT_ROM) build/dos.img &: build/clock tools/firmware.py tools/autoboot.py ../../sd/bios/bochs_legacy \
                            ../../sd/vgabios/vgabios-lgpl ../../sd/fd_1_44m/fdboot.img
	python3 tools/autoboot.py build --divisor $(PC_DIV)

test-autoboot: $(BOOT_ROM) build/dos.img
	iverilog -g2012 -s autoboot_tb -o build/autoboot_tb rtl/autoboot.v sim/autoboot_tb.v
	cd build && vvp autoboot_tb
	PYTHONPATH=tools python3 sim/autoboot_check.py $(PC_DIV)

.PHONY: test-ch9350
test-ch9350:
	mkdir -p build
	iverilog -g2012 -s ch9350_tb -o build/ch9350_tb pc/ch9350.v sim/ch9350_tb.v
	vvp build/ch9350_tb

.PHONY: test-hid
test-hid:
	mkdir -p build
	iverilog -g2012 -s hid_tb -o build/hid_tb pc/hid_set2.v sim/hid_tb.v
	vvp build/hid_tb

.PHONY: test
test: lint test-host test-host-port test-fifo test-io test-memory test-ddr test-disk test-ch9350 test-hid \
      test-keyboard test-pit test-hdmi test-capture test-vga test-autoboot test-scanout

.PHONY: audit
audit: bit
	$(BATCH) -log audit.log -source ../audit.tcl
	python3 tools/check_reports.py build --divider $(PC_DIV)

include net.mk
include pack.mk
