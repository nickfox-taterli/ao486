CXXFLAGS := -std=c++17 -D_FILE_OFFSET_BITS=64 -O3 -Wall -Wextra -I.
probe: ../sim/test.cpp bus.h history.h memory.h timer.h shared.h
	$(CXX) $(CXXFLAGS) $< -o $@

ao486: main.cpp $(wildcard *.h)
	$(CXX) $(CXXFLAGS) $< -o $@

ddr: ../sim/ddr.cpp $(wildcard *.h)
	$(CXX) $(CXXFLAGS) $< -o $@
