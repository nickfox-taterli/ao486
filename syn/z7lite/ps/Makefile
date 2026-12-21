CXXFLAGS := -std=c++17 -O3 -Wall -Wextra -I.
probe: ../sim/test.cpp bus.h memory.h
	$(CXX) $(CXXFLAGS) $< -o $@

ao486: main.cpp $(wildcard *.h)
	$(CXX) $(CXXFLAGS) $< -o $@
