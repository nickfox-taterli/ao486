# 取实际的存储位和读写指针, 不为证明改 FIFO 源码或者给它增加端口.
yosys read_verilog -formal ../../rtl/common/simple_fifo.v sim/fifo_equiv.v
yosys hierarchy -top fifo_equiv
yosys proc
yosys memory_map
yosys flatten
yosys cd fifo_equiv
foreach {name size} {a 16 b 32} {
    yosys connect -set ${name}r $name.rd_index
    yosys connect -set ${name}w $name.wr_index
    for {set i 0} {$i<$size} {incr i} {
        yosys connect -set "m$name\[$i\]" "$name.mem\[$i\]"
    }
}
yosys async2sync
yosys chformal -lower
yosys opt
yosys check -assert
yosys sat -verify -prove-asserts -seq 1 -tempinduct -maxsteps 3
