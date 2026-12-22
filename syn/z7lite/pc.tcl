set rtl [file normalize ../../rtl]
read_verilog [glob $rtl/common/*.v $rtl/ao486/{ao486,exception,global_regs}.v $rtl/ao486/memory/prefetch.v $rtl/ao486/pipeline/*.v]
read_verilog [list rtl/hot_cache.v rtl/split_memory.v rtl/z7_pc.v]
set defines {AO486_TRACE AO486_SPLIT}
set options {}
if {$kind eq "hp"} {
    read_verilog [list rtl/hp_cache.v rtl/ide_read.v rtl/hp_master.v rtl/vbe_watch.v rtl/z7_io.v rtl/escape_row.v]
    lappend defines AO486_HP
    # PLL 和 ARM 读回的时钟一起改. 不传参时用 RTL 里经过实板验收的分频数.
    if {[info exists ::env(HP_DIV)]} {
        set divider $::env(HP_DIV)
        if {![string is integer -strict $divider] || $divider < 1 || $divider > 128} {
            error "HP_DIV 要在 1 到 128 之间"
        }
        lappend options -generic HP_DIV=$divider
    }
}
# 两版都要压低 LUT 数量. 只在布局前做面积优化, GP0 版仍可能放不进 4400 个 Slice.
synth_design -top z7_top -include_dirs $rtl/ao486 -verilog_define $defines -directive AreaOptimized_high {*}$options
