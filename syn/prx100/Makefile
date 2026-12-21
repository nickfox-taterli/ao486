VIVADO ?= /opt/xilinx/Vivado/2024.2/bin/vivado
BATCH = cd build && TMPDIR=$$PWD $(VIVADO) -mode batch -nojournal -notrace
MIG = build/ip/ddr3_intf/ddr3_intf.dcp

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
