# 网卡是单独的构建目标, 不覆盖已经通过验收的自启动位流.
.PHONY: test-wire test-mdio
test-wire: test-mdio
test-mdio:
	mkdir -p build
	iverilog -g2012 -s mdio_tb -o build/mdio.vvp net/mdio.v sim/mdio_tb.sv
	vvp build/mdio.vvp

.PHONY: test-mac
test-wire: test-mac
test-mac:
	mkdir -p build
	iverilog -g2012 -s mac_tb -o build/mac.vvp net/mac.v sim/mac_tb.sv
	vvp build/mac.vvp
