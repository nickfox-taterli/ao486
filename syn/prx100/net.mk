# 网卡是单独的构建目标, 不覆盖已经通过验收的自启动位流.
.PHONY: test-wire test-mdio
test-wire: test-mdio test-shared-boot
test-mdio:
	mkdir -p build
	iverilog -g2012 -s mdio_tb -o build/mdio.vvp net/mdio.v sim/mdio_tb.sv
	vvp build/mdio.vvp

.PHONY: test-shared-boot
test-shared-boot: $(BOOT_ROM) build/dos.img
	iverilog -g2012 -DPRX_ETHERNET -s autoboot_tb -o build/boot_net rtl/autoboot.v net/packet_ram.v sim/autoboot_tb.v
	cd build && vvp boot_net
	PYTHONPATH=tools python3 sim/autoboot_check.py $(PC_DIV) build/autoboot-net.bin

.PHONY: test-mac
test-wire: test-mac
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
