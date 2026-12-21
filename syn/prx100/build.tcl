set here [file dirname [file normalize [info script]]]
create_project -in_memory -part xc7a100tfgg676-2
set_param general.maxThreads 2
read_ip ip/ddr3_intf/ddr3_intf.xci
read_verilog [glob $here/rtl/*.v]
read_xdc $here/board.xdc
synth_design -top prx100 -flatten_hierarchy rebuilt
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
