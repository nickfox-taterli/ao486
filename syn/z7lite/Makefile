VIVADO ?= /opt/xilinx/Vivado/2024.2/bin/vivado
export TMPDIR := $(CURDIR)/build
.PHONY: pc probe
pc probe:
	mkdir -p build
	$(VIVADO) -mode batch -source build.tcl -tclargs $@
	python3 tools/bin.py build/$@/$@.bin build/$@/$@.bin.swap

CORE := ../../rtl/ao486
CPU_RTL := $(wildcard ../../rtl/common/*.v) $(addprefix $(CORE)/,ao486.v exception.v global_regs.v memory/prefetch.v) $(wildcard $(CORE)/pipeline/*.v) rtl/split_memory.v rtl/z7_pc.v
DEFS := --language 1364-2005 --top-module z7_pc -I$(CORE) -DAO486_SPLIT -DAO486_TRACE

.PHONY: lint
lint:
	verilator --lint-only $(DEFS) $(CPU_RTL)

build/model/Vz7_pc__ALL.a: $(CPU_RTL) $(wildcard $(CORE)/autogen/*.v)
	mkdir -p build/model
	verilator --cc --build -j 2 --Mdir build/model $(DEFS) $(CPU_RTL)
