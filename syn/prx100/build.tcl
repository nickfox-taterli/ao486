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
set out .
set defines {AO486_PS2_BYTES AO486_VIDEO}
set target [lindex $argv 0]
set wired [expr {$target in {wire packed}}]
if {$target eq "packed"} {
    read_verilog [glob $here/pack/*.v]
    lappend defines PRX_PACKED
}
if {$wired} {
    set out $target
    file mkdir $out
    read_verilog [glob $here/net/*.v]
    read_xdc $here/net/rgmii.xdc
    lappend defines PRX_ETHERNET
}
synth_design -top prx100 -generic PC_DIV=$::env(PC_DIV) -verilog_define $defines -flatten_hierarchy rebuilt
if {[llength [get_cells -hier -quiet -filter {REF_NAME == ao486 && IS_BLACKBOX}]]} {
    read_checkpoint -cell computer/cpu ao486.dcp
}
set cpu_clk [get_clocks -of_objects [get_pins computer/cpu/clk]]
if {$cpu_clk ne "pc_raw"} {
    error "CPU 时钟应为 pc_raw, 实际为 $cpu_clk"
}

# PC, 像素和 DDR 之间只走整包握手, 格雷码指针和双口 RAM. 跨域布线限制在一个最快时钟周期内.
set domains {pc_raw pixel_raw clk_pll_i}
foreach src $domains {
    foreach dst $domains {
        if {$src ne $dst} {
            set_max_delay -datapath_only -from [get_clocks $src] -to [get_clocks $dst] 10.0
        }
    }
}
# 下载器的双向握手也要检查走线延时. 状态位分别来自 PC, DDR 和 HDMI 配置器.
set_max_delay -datapath_only -from [get_clocks download] -to [get_clocks pc_raw] 10.0
set_max_delay -datapath_only -from [get_clocks {pc_raw clk_pll_i crystal}] -to [get_clocks download] 10.0
if {$wired} {
    source $here/net/paths.tcl
}
write_checkpoint -force $out/synth.dcp
report_utilization -hierarchical -file $out/utilization.rpt
opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force $out/routed.dcp
report_utilization -file $out/area.rpt
report_timing_summary -report_unconstrained -file $out/timing.rpt
report_clock_interaction -file $out/clocks.rpt
report_route_status -file $out/route.rpt
report_drc -file $out/drc.rpt
# 提频时把失败的布线留给分析, 不让 make program 顺手下载时序没过的设计.
foreach delay {min max} {
    set worst [get_timing_paths -delay_type $delay -max_paths 1 -nworst 1]
    if {![llength $worst] || [get_property SLACK $worst] < 0} {
        error "$delay 时序没过, 请看 $out/timing.rpt"
    }
}
write_bitstream -force $out/prx100.bit
