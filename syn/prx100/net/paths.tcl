# 异步指针和握手信号不能跨过两个连续的源数据变化, 所有跨域连线限在 8 ns 内.
foreach pair {{pc_raw rgmii_rx} {rgmii_rx pc_raw}} {
    lassign $pair from to
    set_max_delay -datapath_only -from [get_clocks $from] -to [get_clocks $to] 8.0
}
# MDC 每 32 个 PC 周期翻一圈. 给管理线留出远小于半个 MDC 周期的布线预算.
set_max_delay -datapath_only -from [get_ports eth_mdio] -to [get_clocks pc_raw] 15.0
set_max_delay -datapath_only -from [get_clocks pc_raw] -to [get_ports {eth_mdc eth_mdio eth_reset_n}] 15.0
