VIVADO ?= /opt/xilinx/Vivado/2024.2/bin/vivado
BATCH = cd build && TMPDIR=$$PWD $(VIVADO) -mode batch -nojournal -notrace
MIG = build/ip/ddr3_intf/ddr3_intf.dcp

.PHONY: mig
mig: $(MIG)

$(MIG): ddr3.prj mig.tcl
	mkdir -p build/ip
	$(BATCH) -log mig.log -source ../mig.tcl
	test -s $@
