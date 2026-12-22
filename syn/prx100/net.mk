# 网卡是单独的构建目标, 不覆盖已经通过验收的自启动位流.
.PHONY: test-wire test-mdio
test-wire: test-mdio test-shared-boot
test-mdio:
	mkdir -p build
	iverilog -g2012 -s mdio_tb -o build/mdio.vvp net/mdio.v sim/mdio_tb.sv
	vvp build/mdio.vvp
	for delay in 0 302; do \
		iverilog -g2012 -s mdio_tb -Pmdio_tb.HALF=10 -Pmdio_tb.DELAY=$$delay \
			-o build/mdio-fast.vvp net/mdio.v sim/mdio_tb.sv && vvp build/mdio-fast.vvp || exit 1; \
	done
	iverilog -g2012 -DPRX_RATE_PROBE -s mdio_rate_tb -o build/mdio_rate.vvp net/mdio.v sim/mdio_rate_tb.sv
	vvp build/mdio_rate.vvp

.PHONY: test-shared-boot
test-shared-boot: $(BOOT_ROM) build/dos.img
	iverilog -g2012 -DPRX_ETHERNET -s autoboot_tb -o build/boot_net rtl/autoboot.v net/packet_ram.v sim/autoboot_tb.v
	cd build && vvp boot_net
	PYTHONPATH=tools python3 sim/autoboot_check.py $(PC_DIV) build/autoboot-net.bin

.PHONY: test-mac test-rgmii
test-wire: test-mac test-rgmii
test-rgmii:
	mkdir -p build
	iverilog -g2012 -s rgmii_rx_tb -o build/rgmii.vvp net/rgmii.v sim/rgmii_rx_tb.sv
	vvp build/rgmii.vvp
test-mac:
	mkdir -p build
	iverilog -g2012 -s mac_tb -o build/mac.vvp net/mac.v sim/mac_tb.sv
	vvp build/mac.vvp

NET_RTL = net/adapter.v net/ne2000.v net/packet_ram.v net/mac.v
.PHONY: test-ne2000
test-wire: test-ne2000
test-ne2000:
	mkdir -p build
	verilator --lint-only --language 1364-2005 --top-module prx_adapter $(NET_RTL)
	iverilog -g2012 -s ne2000_tb -o build/ne2000.vvp $(NET_RTL) sim/ne2000_tb.sv
	vvp build/ne2000.vvp

.PHONY: wire-probe
wire-probe: build/wire-probe/probe.bit
build/wire-probe/probe.bit: $(wildcard net/*.v net/*.tcl net/*.xdc) rtl/clocks.v rtl/host_port.v
	mkdir -p build/wire-probe
	cd build/wire-probe && TMPDIR=$$PWD $(VIVADO) -mode batch -nojournal -notrace -log probe.log -source ../../net/probe.tcl
	python3 tools/check_reports.py build/wire-probe --divider 22

.PHONY: lint-wire
test-wire: lint-wire
lint-wire:
	iverilog -g2005 -i -tnull -s prx100 -DPRX_ETHERNET $(PC_DEFS) $(PC_RTL) rtl/*.v net/*.v
	verilator --lint-only --language 1364-2005 --top-module pc -DPRX_ETHERNET $(PC_DEFS) $(PC_RTL)

.PHONY: wire-bit program-wire
wire-bit: build/wire/prx100.bit
build/wire/prx100.bit: build.tcl board.xdc $(BOOT_ROM) $(wildcard net/*.v net/*.tcl net/*.xdc rtl/*.v pc/*.v ../../rtl/soc/*/*.v) \
		../../rtl/soc/vga/vga_font.bin $(MIG) build/ao486.dcp
	mkdir -p build/wire
	$(BATCH) -log wire/build.log -source ../build.tcl -tclargs wire

program-wire: build/wire/prx100.bit
	openFPGALoader -c digilent $(if $(SERIAL),--ftdi-serial $(SERIAL)) --freq 15000000 $<

.PHONY: test-pair
test-wire: test-pair
test-pair:
	mkdir -p build
	$(CC) -std=c11 -Wall -Wextra -Werror -O2 -Inet -I../z7lite/guest sim/pair_test.c -o build/pair_test
	build/pair_test
	PYTHONPATH=tools:net python3 sim/pair_host.py

# 和 Z7 的联网版共用同一个 i486 内核, 根文件系统里换成板间校验程序.
.PHONY: wire-linux run-pair
wire-linux: linux-loader build/wire/bzImage build/wire/initramfs.cpio.gz

build/wire/bzImage: ../z7lite/guest/kernel.sh ../z7lite/guest/8390-ack.patch linux/config.sh
	$(MAKE) -C ../z7lite build/net/bzImage
	mkdir -p build/wire
	cp ../z7lite/build/net/bzImage $@

build/wire/pair: net/pair.c net/service.h net/service.c net/pair.h net/pair_http.h net/pair.html ../z7lite/guest/request.h build/wire/bzImage
	test -x build/linux/output/bin/musl-gcc || $(MAKE) linux
	cd net && ld -m elf_i386 -r -b binary pair.html -o ../build/wire/pair-html.o
	build/linux/output/bin/musl-gcc -march=i486 -Os -I../z7lite/guest -Wall -Wextra -Werror \
		-fno-stack-protector -fcf-protection=none -static -no-pie -Wl,-z,noexecstack -s -o $@ $< net/service.c build/wire/pair-html.o

build/wire/initramfs.cpio.gz: build/wire/pair linux/init linux/files
	sed '/^export PS1/i /bin/pair \&' linux/init > build/wire/init
	sed 's@/init init @/init $(CURDIR)/build/wire/init @' linux/files > build/wire/files
	echo 'file /bin/pair $(CURDIR)/build/wire/pair 755 0 0' >>build/wire/files
	cd build/linux && linux-5.15.180/usr/gen_init_cpio ../wire/files > ../wire/initramfs.cpio
	gzip -9nc build/wire/initramfs.cpio > $@

run-pair: wire-linux
	python3 tools/pcctl.py $(JTAG) boot --ram $(RAM) --kernel build/wire/bzImage \
		--initrd build/wire/initramfs.cpio.gz --ethernet --verify

.PHONY: audit-wire
audit-wire: build/wire/prx100.bit
	cd build/wire && TMPDIR=$$PWD $(VIVADO) -mode batch -nojournal -notrace -log audit.log -source ../../audit.tcl
	python3 tools/check_reports.py build/wire --divider $(PC_DIV)

MINGW_LD ?= i686-w64-mingw32-ld
.PHONY: wire-win95
wire-win95: build/wire/prxpair.exe

build/wire/prxpair.exe: net/pair_win.c net/service.c net/service.h net/pair.h net/pair_http.h net/pair.html ../z7lite/guest/request.h
	mkdir -p build/wire
	cd net && $(MINGW_LD) -r -b binary pair.html -o ../build/wire/pair-html.obj
	$(MINGW_CC) -D__USE_MINGW_ANSI_STDIO=0 -I../z7lite/guest -march=i486 -msoft-float -Wall -Wextra -Werror \
		-Os -ffreestanding -fno-stack-protector -nostdlib -mwindows -Wl,-e,_start \
		-Wl,--major-subsystem-version,4,--minor-subsystem-version,0,--major-os-version,4,--minor-os-version,0 \
		-Wl,--disable-dynamicbase,--disable-nxcompat,--no-insert-timestamp -s -o $@ \
		net/pair_win.c net/service.c build/wire/pair-html.obj -lwsock32 -lgdi32 -luser32 -lkernel32 -lmsvcrt
	! objdump -d $@ | grep -E '\b(endbr32|cmov[a-z]+|cmpxchg8b|sysenter|xmm[0-9]+)\b'
