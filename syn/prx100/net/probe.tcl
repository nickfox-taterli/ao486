set here [file dirname [file normalize [info script]]]
set_param general.maxThreads 1
create_project -in_memory -part xc7a100tfgg676-2
read_verilog [glob $here/*.v $here/../rtl/clocks.v $here/../rtl/host_port.v]
read_xdc $here/rgmii.xdc
synth_design -top prx_wire_probe -verilog_define PRX_RATE_PROBE
set_property CONFIG_VOLTAGE 3.3 [current_design]
set_property CFGBVS VCCO [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
set_property PACKAGE_PIN D18 [get_ports clk50]
set_property IOSTANDARD LVCMOS33 [get_ports clk50]
create_clock -name crystal -period 20 [get_ports clk50]
create_clock -name download -period 33.333 [get_pins host/user1/TCK]
set_max_delay -datapath_only -from [get_clocks download] -to [get_clocks pc_raw] 10.0
set_max_delay -datapath_only -from [get_clocks pc_raw] -to [get_clocks download] 10.0
source $here/paths.tcl
opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force routed.dcp
report_timing_summary -report_unconstrained -file timing.rpt
report_utilization -file area.rpt
report_route_status -file route.rpt
report_cdc -details -file cdc.rpt
check_timing -verbose -file check-timing.rpt
report_drc -file drc.rpt
foreach mode {max min} {
    set p [get_timing_paths -delay_type $mode -max_paths 1]
    if {![llength $p] || [get_property SLACK $p] < 0} {
        error "$mode 时序没过, 请看 build/wire-probe/timing.rpt"
    }
}
write_bitstream -force probe.bit
