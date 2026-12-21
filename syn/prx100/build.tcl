set here [file dirname [file normalize [info script]]]
create_project -in_memory -part xc7a100tfgg676-2
set_param general.maxThreads 1
read_ip ip/ddr3_intf/ddr3_intf.xci
set rtl [file normalize $here/../../rtl]
read_verilog [glob $here/rtl/*.v $here/pc/*.v $rtl/common/*.v \
                   $rtl/soc/{pic,pit,rtc,ps2,vga,hdd,floppy,pc_dma}/*.v]
add_files ao486.dcp
set_property SCOPED_TO_CELLS {computer/cpu} [get_files ao486.dcp]
read_xdc $here/board.xdc
synth_design -top prx100 -generic PC_DIV=$::env(PC_DIV) -verilog_define {AO486_PS2_BYTES AO486_VIDEO} -flatten_hierarchy rebuilt
if {[llength [get_cells -hier -quiet -filter {REF_NAME == ao486 && IS_BLACKBOX}]]} {
    read_checkpoint -cell computer/cpu ao486.dcp
}
set cpu_clk [get_clocks -of_objects [get_pins computer/cpu/clk]]
if {$cpu_clk ne "pc_raw"} {
    error "CPU 时钟应为 pc_raw, 实际为 $cpu_clk"
}

# 这三路时钟之间只走整包握手, 格雷码指针和双口 RAM. 跨域布线限制在一个最快时钟周期内.
set domains {pc_raw pixel_raw clk_pll_i}
foreach src $domains {
    foreach dst $domains {
        if {$src ne $dst} {
            set_max_delay -datapath_only -from [get_clocks $src] -to [get_clocks $dst] 10.0
        }
    }
}
write_checkpoint -force synth.dcp
report_utilization -hierarchical -file utilization.rpt
opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force routed.dcp
report_utilization -file area.rpt
report_timing_summary -report_unconstrained -file timing.rpt
report_clock_interaction -file clocks.rpt
report_route_status -file route.rpt
report_drc -file drc.rpt
# 提频时把失败的布线留给分析, 不让 make program 顺手下载时序没过的设计.
foreach delay {min max} {
    set worst [get_timing_paths -delay_type $delay -max_paths 1 -nworst 1]
    if {![llength $worst] || [get_property SLACK $worst] < 0} {
        error "$delay 时序没过, 请看 timing.rpt"
    }
}
write_bitstream -force prx100.bit
