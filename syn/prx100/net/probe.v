// 单独下载这个小设计可以在 CPU, DDR 和 HDMI 都没起来时查网络.
module prx_wire_probe (
    input wire clk50,
    input wire eth_rxc, eth_rx_ctl,
    input wire [3:0] eth_rxd,
    output wire eth_txc, eth_tx_ctl,
    output wire [3:0] eth_txd,
    output wire eth_reset_n, eth_mdc,
    inout wire eth_mdio
);
    wire clk, ref200, locked;
    clocks genclk (.clk50(clk50), .pc_clk(clk), .ref200(ref200), .locked(locked));
    wire [7:0] op;
    wire [23:0] addr;
    wire [127:0] wdata, phy, stats, debug;
    reg [15:0] control = 0;
`ifdef PRX_RATE_PROBE
    reg [1:0] rate = 0;
    wire [127:0] sample;
    always @(posedge clk) if (op == 4 && addr == 14) rate <= wdata[1:0];
`endif
    wire [127:0] rdata = addr == 11 ? phy : addr == 12 ? stats : addr == 13 ? debug :
`ifdef PRX_RATE_PROBE
                         addr == 14 ? {80'd0, 32'h4d44494f, 14'd0, rate} : addr == 15 ? sample :
`endif
                         {80'd0, 32'h4e494321, control};
    always @(posedge clk) if (op == 4 && addr == 0) control <= wdata[15:0];
    host_port host (
        .clk(clk), .status({6'd0, locked}), .op(op), .addr(addr), .wdata(wdata), .done(1'b1), .rdata(rdata)
    );
    prx_ethernet #(.STARTUP(0)) ethernet (
`ifdef PRX_RATE_PROBE
        .rate(rate), .sample(sample),
`endif
        .clk(clk), .ref200(ref200), .locked(locked), .boot(1'b0), .enabled(control[4]),
        .running(1'b0), .boot_addr(15'd0),
        .port(5'd0), .rd(1'b0), .wr(1'b0), .wdata(8'd0),
        .test(op == 4 && addr[23:5] == 19'h20), .test_addr(addr[4:0]), .test_data(wdata[8:0]),
        .phy(phy), .stats(stats), .debug(debug),
        .eth_rxc(eth_rxc), .eth_rx_ctl(eth_rx_ctl), .eth_rxd(eth_rxd),
        .eth_txc(eth_txc), .eth_tx_ctl(eth_tx_ctl), .eth_txd(eth_txd),
        .eth_reset_n(eth_reset_n), .eth_mdc(eth_mdc), .eth_mdio(eth_mdio)
    );
endmodule
