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

build/probe.rom: sim/probe.S
	mkdir -p build
	as --32 -o build/probe.o $<
	ld -m elf_i386 -Ttext=0 -e 0 --oformat binary -o $@ build/probe.o

CXXFLAGS := -std=c++17 -D_FILE_OFFSET_BITS=64 -O3 -Wall -Wextra -Ips
VINC = $(shell verilator -getenv VERILATOR_ROOT)/include
MODEL_CXX = $(CXXFLAGS) -DMODEL -Ibuild/model -isystem $(VINC) -pthread
build/sim-test: sim/test.cpp build/model/Vz7_pc__ALL.a ps/bus.h ps/memory.h
	$(CXX) $(MODEL_CXX) $(filter-out %.h,$^) build/model/libverilated.a -o $@

.PHONY: sim-test
sim-test: build/sim-test build/probe.rom
	build/sim-test build/probe.rom

.PHONY: sim-devices
sim-devices: build/devices
	build/devices

build/devices: sim/devices.cpp $(wildcard ps/*.h)
	mkdir -p build
	$(CXX) $(CXXFLAGS) $< -o $@

build/sim-pc: ps/main.cpp build/model/Vz7_pc__ALL.a $(wildcard ps/*.h)
	$(CXX) $(MODEL_CXX) $(filter-out %.h,$^) build/model/libverilated.a -o $@
