VIVADO ?= /opt/xilinx/Vivado/2024.2/bin/vivado
export TMPDIR := $(CURDIR)/build
.PHONY: probe
probe:
	mkdir -p build
	$(VIVADO) -mode batch -source build.tcl -tclargs $@
	python3 tools/bin.py build/$@/$@.bin build/$@/$@.bin.swap
