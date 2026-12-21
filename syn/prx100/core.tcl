# 核心单独综合. PC 外设和 HDMI 改起来比较勤, 这样不用每次重跑几万行译码.
set here [file dirname [file normalize [info script]]]
set rtl [file normalize $here/../../rtl]
create_project -in_memory -part xc7a100tfgg676-2
set_param general.maxThreads 1
read_verilog [glob $rtl/common/*.v $rtl/ao486/{ao486,exception,avalon_io,global_regs}.v \
                    $rtl/ao486/memory/*.v $rtl/ao486/pipeline/*.v]
read_xdc $here/core.xdc
synth_design -top ao486 -mode out_of_context -include_dirs $rtl/ao486 \
    -verilog_define {AO486_TRACE AO486_FULL_IO AO486_WRITE_THROUGH AO486_PREFETCH_SPARE} -flatten_hierarchy rebuilt
report_utilization -hierarchical -file core_area.rpt
report_timing_summary -file core_time.rpt
# 独立估频的时钟不要跟进整机. CPU 和外设实际共用 PLL 的同一路输出.
reset_timing
write_checkpoint -force ao486.dcp
