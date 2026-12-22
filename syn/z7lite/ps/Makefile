CXXFLAGS := -std=c++17 -D_FILE_OFFSET_BITS=64 -O3 -Wall -Wextra -I. -I/usr/include/slirp
probe: ../sim/test.cpp bus.h ide.h history.h memory.h timer.h shared.h
	$(CXX) $(CXXFLAGS) $< -o $@

ao486: main.cpp $(wildcard *.h)
	$(CXX) $(CXXFLAGS) $< -ldl -o $@

ddr: ../sim/ddr.cpp $(wildcard *.h)
	$(CXX) $(CXXFLAGS) $< -o $@
