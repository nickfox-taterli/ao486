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
