set here [file dirname [file normalize [info script]]]
create_project -in_memory -part xc7a100tfgg676-2
set_param general.maxThreads 1
read_ip ip/ddr3_intf/ddr3_intf.xci
set rtl [file normalize $here/../../rtl]
read_verilog [glob $here/rtl/*.v $here/pc/*.v $rtl/common/*.v \
                   $rtl/soc/{pic,pit,rtc,ps2,vga,hdd,floppy,pc_dma}/*.v]
read_verilog ao486_stub.v
read_xdc $here/board.xdc
synth_design -top prx100 -verilog_define {AO486_PS2_BYTES AO486_VIDEO} -flatten_hierarchy rebuilt
read_checkpoint -cell [get_cells -hier -filter {REF_NAME == ao486}] ao486.dcp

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
write_bitstream -force prx100.bit
