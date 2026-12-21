set rtl [file normalize ../../rtl]
read_verilog [glob $rtl/common/*.v $rtl/ao486/{ao486,exception,global_regs}.v $rtl/ao486/memory/prefetch.v $rtl/ao486/pipeline/*.v]
read_verilog [list rtl/hot_cache.v rtl/split_memory.v rtl/z7_pc.v]
if {$kind eq "hp"} {
    read_verilog [list rtl/hp_cache.v rtl/hp_master.v]
    synth_design -top z7_top -include_dirs $rtl/ao486 -verilog_define {AO486_TRACE AO486_SPLIT AO486_HP} -directive AreaOptimized_high
} else {
    synth_design -top z7_top -include_dirs $rtl/ao486 -verilog_define {AO486_TRACE AO486_SPLIT}
}
