opt_design -directive ExploreArea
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
