# 重新打开最终布线的设计, 列全外部引脚和跨时钟路径. 检查时要结合使能和握手.
set_param general.maxThreads 1
open_checkpoint routed.dcp
check_timing -verbose -file check-timing.rpt
report_cdc -details -file cdc.rpt
report_timing_summary -delay_type min_max -max_paths 3 -file top-three.rpt
