# RTL8201F Rev 1.4, 9.2.1 和 9.2.2. RX 在上升沿前后各稳 10 ns.
# 板上线长没有实测, RX 留 1 ns 偏差, TX 时钟和数据往返共留 2 ns.
set_input_delay -clock mii_rx -min 9.000 [get_ports {eth_rxd[*] eth_rx_dv}]
set_input_delay -clock mii_rx -max 31.000 [get_ports {eth_rxd[*] eth_rx_dv}]
set_output_delay -clock mii_tx -min 0.000 [get_ports {eth_txd[*] eth_tx_en}]
set_output_delay -clock mii_tx -max 12.000 [get_ports {eth_txd[*] eth_tx_en}]
