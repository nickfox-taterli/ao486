set rtl [file normalize ../../rtl]
read_verilog [glob $rtl/common/*.v $rtl/ao486/{ao486,exception,global_regs}.v $rtl/ao486/memory/prefetch.v $rtl/ao486/pipeline/*.v]
read_verilog [list rtl/hot_cache.v rtl/split_memory.v rtl/z7_pc.v]
set defines {AO486_TRACE AO486_SPLIT}
if {$kind eq "hp"} {
    read_verilog [list rtl/hp_cache.v rtl/hp_master.v]
    lappend defines AO486_HP
}
# 两版都要压低 LUT 数量. 只在布局前做面积优化, GP0 版仍可能放不进 4400 个 Slice.
synth_design -top z7_top -include_dirs $rtl/ao486 -verilog_define $defines -directive AreaOptimized_high
