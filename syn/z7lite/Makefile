VIVADO ?= /opt/xilinx/Vivado/2024.2/bin/vivado
HP_DIV ?= 23
export HP_DIV
export TMPDIR := $(CURDIR)/build
.PHONY: pc probe hp
pc probe hp:
	mkdir -p build
	rm -f build/$@/$@.bin.swap build/$@/$@.bin build/$@/$@.bit
	$(VIVADO) -mode batch -source build.tcl -tclargs $@
	python3 tools/bin.py build/$@/$@.bin build/$@/$@.bin.swap

CORE := ../../rtl/ao486
CPU_RTL := $(wildcard ../../rtl/common/*.v) $(addprefix $(CORE)/,ao486.v exception.v global_regs.v memory/prefetch.v) $(wildcard $(CORE)/pipeline/*.v) rtl/hot_cache.v rtl/split_memory.v rtl/z7_pc.v
DEFS := --language 1364-2005 --top-module z7_pc -I$(CORE) -DAO486_SPLIT -DAO486_TRACE

.PHONY: lint
lint:
	verilator --lint-only $(DEFS) $(CPU_RTL)
	verilator --lint-only $(DEFS) -DAO486_HP $(CPU_RTL) rtl/hp_cache.v rtl/ide_read.v rtl/vbe_watch.v rtl/z7_io.v rtl/escape_row.v

build/model/Vz7_pc__ALL.a: $(CPU_RTL) $(wildcard $(CORE)/autogen/*.v)
	mkdir -p build/model
	verilator --cc --build -j 2 --Mdir build/model $(DEFS) $(CPU_RTL)

build/probe.rom: sim/probe.S
	mkdir -p build
	as --32 -o build/probe.o $<
	ld -m elf_i386 -Ttext=0 -e 0 --oformat binary -o $@ build/probe.o

SLIRP_INCLUDE ?= /usr/include/slirp
CXXFLAGS := -std=c++17 -D_FILE_OFFSET_BITS=64 -O3 -Wall -Wextra -Ips -I$(SLIRP_INCLUDE)
VINC = $(shell verilator -getenv VERILATOR_ROOT)/include
MODEL_CXX = $(CXXFLAGS) -DMODEL -Ibuild/model -isystem $(VINC) -pthread
build/sim-test: sim/test.cpp sim/rows.h build/model/Vz7_pc__ALL.a ps/bus.h ps/ide.h ps/history.h ps/memory.h ps/timer.h ps/shared.h
	$(CXX) $(MODEL_CXX) $(filter-out %.h,$^) build/model/libverilated.a -o $@

.PHONY: sim-test
sim-test: build/sim-test build/probe.rom
	build/sim-test build/probe.rom
	build/sim-test build/probe.rom --no-cache

.PHONY: sim-devices
sim-devices: build/devices
	build/devices

build/devices: sim/devices.cpp sim/rows.h $(wildcard ps/*.h)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $< -o $@

build/sim-pc: ps/main.cpp build/model/Vz7_pc__ALL.a $(wildcard ps/*.h)
	$(CXX) $(MODEL_CXX) $(filter-out %.h,$^) build/model/libverilated.a -ldl -o $@

ARM_CXX ?= arm-linux-gnueabihf-g++
ARM_FLAGS := $(CXXFLAGS) -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard
build/ao486: ps/main.cpp $(wildcard ps/*.h)
	mkdir -p build
	$(ARM_CXX) $(ARM_FLAGS) $< -ldl -o $@
build/probe-arm: sim/test.cpp sim/rows.h ps/memory.h ps/bus.h ps/ide.h ps/history.h ps/timer.h ps/shared.h
	mkdir -p build
	$(ARM_CXX) $(ARM_FLAGS) $< -o $@

build/scratch.img: tools/media.py
	mkdir -p build
	python3 $< $@

RAM ?= 32
LINUX := ../prx100/build/linux
.PHONY: linux
linux:
	$(MAKE) -C ../prx100 linux
	$(MAKE) build/linux-$(RAM).az7

build/initramfs.cpio.gz: ../prx100/linux/init ../prx100/linux/files $(LINUX)/busybox-1.37.0/busybox
	mkdir -p build
	sed 's/hostname prx100/hostname z7lite/' $< > build/init
	sed 's@/init init @/init $(CURDIR)/build/init @' ../prx100/linux/files > build/files
	cd $(LINUX) && linux-5.15.180/usr/gen_init_cpio $(CURDIR)/build/files > $(CURDIR)/build/initramfs.cpio
	gzip -9nc build/initramfs.cpio > $@

.PHONY: lab
lab: build/lab-128.az7

build/lab.cpio.gz: tools/build_lab.sh guest/lab.c desk/examples/queens.c ../prx100/linux/init ../prx100/linux/files
	mkdir -p build
	bash tools/build_lab.sh

build/lab-128.az7: build/lab.cpio.gz tools/media.py $(LINUX)/bzImage ../prx100/build/linux.img ../prx100/tools/bzboot.py
	python3 tools/media.py $@ --ram 128 --kernel $(LINUX)/bzImage --initrd $<

build/linux-%.az7: build/initramfs.cpio.gz tools/media.py $(LINUX)/bzImage ../prx100/build/linux.img ../prx100/tools/bzboot.py
	python3 tools/media.py $@ --ram $* --kernel $(LINUX)/bzImage --initrd $<

MINGW_CC ?= i686-w64-mingw32-gcc
.PHONY: win95-test
win95-test: build/z7test.exe

build/z7test.exe: ../prx100/win95/prxtest.c
	mkdir -p build
	$(MINGW_CC) -DAO486_Z7 -march=i486 -msoft-float -Wall -Wextra -Os -ffreestanding -fno-stack-protector \
		-nostdlib -mwindows -Wl,-e,_start,--major-subsystem-version,4,--minor-subsystem-version,0 \
		-Wl,--major-os-version,4,--minor-os-version,0,--disable-dynamicbase,--disable-nxcompat \
		-Wl,--no-insert-timestamp -s -o $@ $< -lkernel32 -luser32

.PHONY: sim-gp
sim-gp:
	mkdir -p build
	iverilog -g2012 -s gp_tb -o build/gp.vvp rtl/gp_slave.v sim/gp_tb.sv
	vvp build/gp.vvp

.PHONY: sim-cache
sim-cache:
	mkdir -p build
	iverilog -g2012 -s cache_tb -o build/cache.vvp rtl/hot_cache.v sim/cache_tb.sv
	vvp build/cache.vvp

.PHONY: sim-memory test test-host
sim-memory: build/memory
	build/memory

build/memory: sim/memory.cpp ps/memory.h
	mkdir -p build
	$(CXX) $(CXXFLAGS) $< -o $@

test-host:
	PYTHONPATH=tools python3 -B sim/test_host.py

test: lint test-host sim-mult sim-rows sim-mandel sim-views sim-ide sim-pio sim-fetch sim-gp sim-hp sim-physical sim-cache sim-nic sim-memory sim-devices sim-test sim-direct

.PHONY: runtime
runtime: build/pio-arm build/pio.rom build/ao486 build/probe-arm build/probe.rom build/dos.img build/scratch.img build/ddr-arm build/ddr.rom
	mkdir -p build/board
	cp build/ao486 build/probe.rom build/dos.img build/scratch.img tools/load.sh build/board/
	cp build/probe-arm build/board/probe
	cp build/ddr-arm build/board/ddr
	cp build/pio-arm build/board/pio
	cp build/ddr.rom build/pio.rom build/board/
	cp ../../sd/bios/bochs_legacy ../../sd/vgabios/vgabios-lgpl build/board/

build/Z7BENCH.COM: guest/bench.S
	mkdir -p build
	as --32 $< -o build/bench.o
	ld -m elf_i386 -Ttext=0x100 --oformat binary build/bench.o -o $@

build/dos.img: build/Z7BENCH.COM ../prx100/tools/autoboot.py ../../sd/fd_1_44m/fdboot.img
	mkdir -p build
	PYTHONPATH=../prx100/tools python3 -c 'import autoboot,pathlib;pathlib.Path("$@").write_bytes(autoboot.minimal_disk())'
	cp $< build/dosbench.tmp
	TZ=UTC touch -t 200609030010 build/dosbench.tmp
	TZ=UTC mcopy -m -i $@ build/dosbench.tmp ::Z7BENCH.COM

.PHONY: sim-ide
sim-ide:
	mkdir -p build
	iverilog -g2012 -s ide_tb -I$(CORE) -DAO486_HP -o build/ide.vvp $(CORE)/memory/prefetch.v rtl/hp_cache.v rtl/ide_read.v rtl/split_memory.v sim/ide_tb.sv
	vvp build/ide.vvp

.PHONY: sim-fetch
sim-fetch:
	mkdir -p build
	iverilog -g2012 -s fetch_tb -I$(CORE) -o build/fetch.vvp $(CORE)/memory/prefetch.v rtl/hot_cache.v rtl/split_memory.v sim/fetch_tb.sv
	vvp build/fetch.vvp
	iverilog -g2012 -s fetch_tb -I$(CORE) -DAO486_HP -o build/fetch-hp.vvp $(CORE)/memory/prefetch.v rtl/hp_cache.v rtl/ide_read.v rtl/split_memory.v sim/fetch_tb.sv
	vvp build/fetch-hp.vvp

.PHONY: sim-hp
sim-hp:
	mkdir -p build
	iverilog -g2012 -s hp_tb -o build/hp.vvp rtl/hp_master.v sim/hp_tb.sv
	vvp build/hp.vvp
	iverilog -g2012 -s hp_writes_tb -o build/hp-writes.vvp rtl/hp_master.v rtl/vbe_watch.v sim/hp_writes_tb.sv
	vvp build/hp-writes.vvp
	iverilog -g2012 -s vbe_watch_tb -o build/vbe.vvp rtl/vbe_watch.v sim/vbe_watch_tb.sv
	vvp build/vbe.vvp

.PHONY: sim-physical
sim-physical:
	mkdir -p build
	iverilog -g2012 -s physical_tb -o build/physical.vvp rtl/hp_cache.v sim/physical_tb.sv
	vvp build/physical.vvp
	iverilog -g2012 -s hp_system_tb -o build/hp-system.vvp rtl/hp_cache.v rtl/hp_master.v sim/hp_system_tb.sv
	vvp build/hp-system.vvp

HP_DEFS = $(CXXFLAGS) -DMODEL -DMODEL_HP -Ibuild/hp-model -isystem $(VINC) -pthread
build/hp-model/Vz7_pc__ALL.a: $(CPU_RTL) rtl/hp_cache.v rtl/ide_read.v rtl/vbe_watch.v rtl/z7_io.v rtl/escape_row.v $(wildcard $(CORE)/autogen/*.v)
	mkdir -p build/hp-model
	verilator --cc --build -j 2 --Mdir build/hp-model $(DEFS) -DAO486_HP $(CPU_RTL) rtl/hp_cache.v rtl/ide_read.v rtl/vbe_watch.v rtl/z7_io.v rtl/escape_row.v

build/sim-direct: sim/test.cpp sim/rows.h build/hp-model/Vz7_pc__ALL.a $(wildcard ps/*.h)
	$(CXX) $(HP_DEFS) $(filter-out %.h,$^) build/hp-model/libverilated.a -o $@

build/sim-pc-hp: ps/main.cpp build/hp-model/Vz7_pc__ALL.a $(wildcard ps/*.h)
	$(CXX) $(HP_DEFS) $(filter-out %.h,$^) build/hp-model/libverilated.a -ldl -o $@

.PHONY: sim-direct
sim-direct: build/sim-direct build/probe.rom
	build/sim-direct build/probe.rom
	build/sim-direct build/probe.rom --no-cache

build/pio.rom: sim/pio.S
	mkdir -p build
	as --32 $< -o build/pio.o
	ld -m elf_i386 -Ttext=0 -e 0 --oformat binary build/pio.o -o $@

build/pio-arm: sim/pio.cpp $(wildcard ps/*.h)
	mkdir -p build
	$(ARM_CXX) $(ARM_FLAGS) $< -o $@

build/sim-pio: sim/pio.cpp build/hp-model/Vz7_pc__ALL.a $(wildcard ps/*.h)
	$(CXX) $(HP_DEFS) $(filter-out %.h,$^) build/hp-model/libverilated.a -o $@

.PHONY: sim-pio
sim-pio: build/sim-pio build/pio.rom
	build/sim-pio build/pio.rom 16 1

build/ddr.rom: sim/ddr.S
	mkdir -p build
	as --32 $< -o build/ddr.o
	ld -m elf_i386 -Ttext=0 -e 0 --oformat binary build/ddr.o -o $@

build/ddr-arm: sim/ddr.cpp $(wildcard ps/*.h)
	mkdir -p build
	$(ARM_CXX) $(ARM_FLAGS) $< -o $@

build/sim-ddr: sim/ddr.cpp build/hp-model/Vz7_pc__ALL.a $(wildcard ps/*.h)
	$(CXX) $(HP_DEFS) $(filter-out %.h,$^) build/hp-model/libverilated.a -o $@

.PHONY: sim-ddr
sim-ddr: build/ddr.rom build/sim-ddr
	build/sim-ddr build/ddr.rom 2

.PHONY: sim-nic
sim-nic: build/nic
	build/nic

build/nic: sim/nic.cpp $(wildcard ps/*.h)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $< -o $@

.PHONY: sim-net
sim-net: build/net-test
	build/net-test

build/net-test: sim/net.cpp ps/network.h ps/ne2000.h
	mkdir -p build
	$(CXX) $(CXXFLAGS) $< -ldl -o $@

.PHONY: net
net: build/net/bzImage
	$(MAKE) -C ../prx100 linux-loader
	$(MAKE) build/net-$(RAM).az7

build/net/bzImage: guest/kernel.sh guest/8390-ack.patch ../prx100/linux/config.sh
	mkdir -p build
	bash guest/kernel.sh

build/net/z7httpd: guest/web.c guest/exchange.h guest/request.h guest/index.html build/net/bzImage
	cd guest && ld -m elf_i386 -r -b binary index.html -o ../build/net/index.o
	$(LINUX)/output/bin/musl-gcc -march=i486 -Os -Wall -Wextra -fno-stack-protector -fcf-protection=none \
		-static -no-pie -Wl,-z,noexecstack -s -o $@ $< build/net/index.o
	! objdump -d $@ | grep -E '\b(endbr32|cmov[a-z]+|cmpxchg8b|sysenter)\b'

build/net/initramfs.cpio.gz: build/net/z7httpd ../prx100/linux/init ../prx100/linux/files
	sed -e 's/hostname prx100/hostname z7lite/' -e '/^export PS1/i /bin/z7httpd >/dev/ttyS0 2>\&1 \&' ../prx100/linux/init > build/net/init
	sed 's@/init init @/init $(CURDIR)/build/net/init @' ../prx100/linux/files > build/net/files
	echo 'file /bin/z7httpd $(CURDIR)/build/net/z7httpd 755 0 0' >>build/net/files
	cd $(LINUX) && linux-5.15.180/usr/gen_init_cpio $(CURDIR)/build/net/files > $(CURDIR)/build/net/initramfs.cpio
	gzip -9nc build/net/initramfs.cpio > $@

build/net-%.az7: build/net/initramfs.cpio.gz build/net/bzImage tools/media.py ../prx100/build/linux.img
	python3 tools/media.py $@ --ram $* --kernel build/net/bzImage --initrd $< --nic

MINGW_LD ?= i686-w64-mingw32-ld
.PHONY: win95-net
win95-net: build/z7web.exe

build/index.obj: guest/index.html
	mkdir -p build
	cd guest && $(MINGW_LD) -r -b binary index.html -o ../build/index.obj

build/z7web.exe: guest/winweb.c guest/request.h guest/exchange.h build/index.obj
	$(MINGW_CC) -march=i486 -msoft-float -Wall -Wextra -Os -ffreestanding -fno-stack-protector \
		-nostdlib -mwindows -Wl,-e,_start,--major-subsystem-version,4,--minor-subsystem-version,0 \
		-Wl,--major-os-version,4,--minor-os-version,0,--disable-dynamicbase,--disable-nxcompat \
		-Wl,--no-insert-timestamp -s -o $@ $< build/index.obj -lwsock32 -lgdi32 -lkernel32 -luser32

# 这几张盘都用调试端口报告结果. 扇区读写和内存传送还要用 BIOS 搬第二阶段.
build/smc.img build/burst.img build/move.img: build/%.img: sim/%.S
	mkdir -p build
	as --32 -o build/$*.o $<
	ld -m elf_i386 -Ttext 0x7c00 --oformat binary -o $@ build/$*.o
	test "$$(stat -c %s $@)" = $(if $(filter smc,$*),512,2048)
	truncate -s 516096 $@

# 同一张引导盘给 PS 上的 TCG 和 PL 上的 ao486, 计时仍然用客机自己的 8254.
build/compare.img: ../prx100/boot/bench.S
	mkdir -p build
	as --32 --defsym COMPARE=1 -o build/compare.o $<
	ld -m elf_i386 -Ttext 0x7c00 --oformat binary -o $@ build/compare.o
	test "$$(stat -c %s $@)" = 2048
	truncate -s 516096 $@

# Debian 的 seabios 包里有这份 ISA 显卡固件. 锁定实机试过的版本, 不随工程分发.
VBE_ROM ?= /usr/share/seabios/vgabios-isavga.bin
.PHONY: vbe-rom
vbe-rom:
	mkdir -p build
	printf '812a1ba3b1f5867089d90da22cff3253926cfe915f7c7cf58e267969cb512e47  %s\n' "$(VBE_ROM)" | sha256sum -c
	cp "$(VBE_ROM)" build/vgabios-vbe.bin

.PHONY: win95-compare
win95-compare: build/race.exe build/dense.exe build/mandel.exe build/coop.exe
build/race.exe: guest/race.c
build/dense.exe build/mandel.exe build/coop.exe: guest/mandel.c guest/mandel.h
build/dense.exe: RENDER_FLAGS := -DZ7_DENSE
build/mandel.exe: ps/orbit.h
build/coop.exe: guest/coop.h guest/view.h guest/explore.h
build/coop.exe: RENDER_FLAGS := -DZ7_COOP
build/race.exe build/dense.exe build/mandel.exe build/coop.exe:
	mkdir -p build
	$(MINGW_CC) $(RENDER_FLAGS) -march=i486 -msoft-float -Wall -Wextra -Werror -Os -ffreestanding -fno-stack-protector \
		-nostdlib -mwindows -Wl,-e,_start,--major-subsystem-version,4,--minor-subsystem-version,0 \
		-Wl,--major-os-version,4,--minor-os-version,0,--disable-dynamicbase,--disable-nxcompat \
		-Wl,--no-insert-timestamp -s -o $@ $< -lkernel32 -luser32 -lgdi32
	! objdump -d $@ | grep -E '\b(endbr32|cmov[a-z]+|cmpxchg8b|sysenter|xmm[0-9]+)\b'


.PHONY: sim-rows
sim-rows: build/rows/Vescape_row
	build/rows/Vescape_row

build/rows/Vescape_row: rtl/escape_row.v sim/rows.cpp sim/rows.h ps/orbit.h
	mkdir -p build/rows
	verilator --cc --exe --build -j 2 --Mdir build/rows --language 1364-2005 --top-module escape_row $(filter-out %.h,$^)

.PHONY: sim-mandel
sim-mandel: build/mandel-host build/dense-host
	python3 -B sim/mandel.py ./build/mandel-host ./build/dense-host

build/dense-host: RENDER_FLAGS := -DZ7_DENSE
build/mandel-host build/dense-host: sim/mandel.c guest/mandel.h ps/orbit.h
	mkdir -p build
	$(CC) $(RENDER_FLAGS) -std=c99 -Iguest -O2 -Wall -Wextra -Werror -o $@ $<

.PHONY: sim-views
sim-views: build/views
	python3 -BS sim/views.py --native ./build/views

build/views: sim/views.cpp guest/view.h guest/mandel.h guest/coop.h ps/row.h ps/orbit.h
	mkdir -p build
	$(CXX) $(CXXFLAGS) -Werror $< -o $@

.PHONY: desk test-desk
desk: build/desk-arm
build/desk-arm: Makefile desk/examples/queens.c $(wildcard desk/*.go desk/*.js desk/*.css desk/*.html desk/*.json) desk/go.mod
	mkdir -p build
	cd desk && CGO_ENABLED=0 GOOS=linux GOARCH=arm GOARM=7 go build -trimpath -buildvcs=false -ldflags="-s -w" -o ../$@ .

test-desk:
	mkdir -p build
	cd desk && go test ./... && go vet ./...

.PHONY: tcg-a9
tcg-a9:
	bash tools/build_tcg.sh

.PHONY: prove-stack
prove-stack:
	mkdir -p build
	yosys -s sim/stack.ys

.PHONY: sim-mult
sim-mult: sim/mult.v ../../rtl/common/simple_mult.v
	mkdir -p build
	iverilog -g2012 -s mult_test -DAO486_HP -o build/mult.vvp $^
	vvp build/mult.vvp

.PHONY: prove-decode
prove-decode:
	mkdir -p build
	yosys -s sim/decode.ys
