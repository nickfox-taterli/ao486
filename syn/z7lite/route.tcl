opt_design -directive ExploreArea
place_design
phys_opt_design
route_design
# 7010 上只差几十皮秒时, 先沿着实际布线再调整一次寄存器位置, 最后仍按两种时序验收.
foreach mode {max min} {
    set path [get_timing_paths -delay_type $mode -max_paths 1]
    if {[llength $path] && [get_property SLACK $path] < 0} {
        phys_opt_design -directive AggressiveExplore
        break
    }
}
write_checkpoint -force $dir/route.dcp
report_timing_summary -file $dir/timing.rpt -report_unconstrained
report_utilization -file $dir/total.rpt
report_utilization -hierarchical -file $dir/final.rpt
report_route_status -file $dir/route.rpt
report_drc -file $dir/drc.rpt
report_cdc -details -file $dir/cdc.rpt
check_timing -verbose -file $dir/check-timing.rpt
# 报告都留着方便复盘. 任一方向时序没过, 就不生成可部署的文件.
foreach mode {min max} {
    set path [get_timing_paths -delay_type $mode -max_paths 1]
    if {[llength $path] == 0 || [get_property SLACK $path] < 0} {
        error "$mode 时序没过, 请看 $dir/timing.rpt"
    }
}
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
write_bitstream -bin_file -force $dir/$kind.bit
