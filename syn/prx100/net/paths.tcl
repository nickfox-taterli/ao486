# 异步指针和握手信号不能跨过两个连续的源数据变化, 所有跨域连线限在 8 ns 内.
foreach pair {{pc_raw rgmii_rx} {rgmii_rx pc_raw}} {
    lassign $pair from to
    set_max_delay -datapath_only -from [get_clocks $from] -to [get_clocks $to] 8.0
}
# 每 32 个 PC 周期打一拍 MDC. RTL8211E 手册 9.6.1 给出 0 到 300 ns 和前后各 10 ns.
# 板上走线另留 2 ns. PHY 在上升沿换数据, PC 在第 28 拍采样, 距下一次变化还有 4 拍.
create_generated_clock -name mdc -source [get_pins ethernet/management/eth_mdc_reg/C] \
    -divide_by 32 [get_ports eth_mdc]
set_input_delay -clock mdc -min -2.000 [get_ports eth_mdio]
set_input_delay -clock mdc -max 302.000 [get_ports eth_mdio]
set_multicycle_path -setup -end 28 -from [get_ports eth_mdio] -to [get_clocks pc_raw]
set_multicycle_path -hold -end 31 -from [get_ports eth_mdio] -to [get_clocks pc_raw]

# 写数据和三态控制都在 MDC 下降沿改变, 前后两个相邻上升沿各离它 16 拍.
set_output_delay -clock mdc -max 12.000 [get_ports eth_mdio]
set_output_delay -clock mdc -min -12.000 [get_ports eth_mdio]
set_multicycle_path -setup -start 16 -from [get_clocks pc_raw] -to [get_ports eth_mdio]
set_multicycle_path -hold -start 31 -from [get_clocks pc_raw] -to [get_ports eth_mdio]
set_max_delay -datapath_only -from [get_clocks pc_raw] -to [get_ports eth_reset_n] 15.0
