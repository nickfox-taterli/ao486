set_param general.maxThreads 2
set kind [lindex $argv 0]
set dir [file normalize build/$kind]
create_project -force aoz7 $dir -part xc7z010clg400-2
source ps7.tcl
set_property generate_synth_checkpoint false [get_files z7_ps.xci]
generate_target all $ps
read_verilog [list rtl/gp_slave.v rtl/z7_top.v]
read_xdc board.xdc
if {$kind eq "probe"} {
    synth_design -top z7_top -verilog_define Z7_PROBE
} else {
    source pc.tcl
}
# L14 是普通 IO. 综合完成后才能拿到时钟输入缓冲的输出线.
set_property CLOCK_DEDICATED_ROUTE FALSE [get_nets eth_tx_clk_IBUF]
write_checkpoint -force $dir/synth.dcp
report_utilization -hierarchical -file $dir/area.rpt
opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force $dir/route.dcp
report_timing_summary -file $dir/timing.rpt -report_unconstrained
report_utilization -file $dir/total.rpt
report_utilization -hierarchical -file $dir/final.rpt
report_route_status -file $dir/route.rpt
report_drc -file $dir/drc.rpt
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
write_bitstream -bin_file -force $dir/$kind.bit
