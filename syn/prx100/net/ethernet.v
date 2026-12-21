// 复位和 CPU 停机时, JTAG 可以借同一组端口模拟驱动. 运行后只读状态和计数.
module prx_ethernet #(
    parameter STARTUP = 1
) (
    input wire clk, ref200, locked,
`ifdef PRX_RATE_PROBE
    input wire [1:0] rate,
`endif
    input wire boot, enabled, running,
    input wire [14:0] boot_addr,
    output wire [8:0] boot_data,

    input wire [4:0] port,
    input wire rd, wr,
    input wire [7:0] wdata,
    output wire [7:0] rdata,
    output wire irq,
    input wire test,
    input wire [4:0] test_addr,
    input wire [8:0] test_data,
    output wire [127:0] phy, stats, debug,

    input wire eth_rxc, eth_rx_ctl,
    input wire [3:0] eth_rxd,
    output wire eth_txc, eth_tx_ctl,
    output wire [3:0] eth_txd,
    output wire eth_reset_n, eth_mdc,
    inout wire eth_mdio
);
    wire [31:0] phy_id;
    wire [15:0] phy_status;
    wire present, calibrated;
    (* ASYNC_REG = "TRUE" *) reg [1:0] ready = 0;
    always @(posedge clk) ready <= {ready[0], calibrated};
    prx_mdio management (
`ifdef PRX_RATE_PROBE
        .rate(rate),
`endif
        .clk(clk), .eth_reset_n(eth_reset_n), .eth_mdc(eth_mdc), .eth_mdio(eth_mdio),
        .phy_id(phy_id), .phy_status(phy_status), .present(present)
    );
    wire net_clk, rx_step, rx_valid, rx_error, tx_valid, tx_step;
    wire [7:0] rx_byte, tx_byte;
    reg slow = 0;
    always @(posedge clk) slow <= present && !phy_status[15];
    prx_rgmii link_io (
        .ref200(ref200), .locked(locked), .calibrated(calibrated),
        .eth_rxc(eth_rxc), .eth_rx_ctl(eth_rx_ctl), .eth_rxd(eth_rxd),
        .eth_txc(eth_txc), .eth_tx_ctl(eth_tx_ctl), .eth_txd(eth_txd),
        .slow(slow), .net_clk(net_clk),
        .rx_byte(rx_byte), .rx_step(rx_step), .rx_valid(rx_valid), .rx_error(rx_error),
        .tx_byte(tx_byte), .tx_valid(tx_valid), .tx_step(tx_step)
    );

    wire [15:0] good, bad, overrun;
    reg [7:0] answer = 0;
    reg record = 0;
    wire probe = test && enabled && !running;
    always @(posedge clk) begin
        record <= probe && test_data[8];
        if (record) answer <= rdata;
    end
    assign phy = {16'h4e45, phy_id, phy_status, good, bad, overrun,
                  4'd0, enabled, irq, ready[1], present, answer};
    prx_adapter #(.STARTUP(STARTUP)) card (
        .clk(clk), .rst_n(enabled), .boot(boot), .boot_addr(boot_addr), .boot_data(boot_data),
        .port(probe ? test_addr : port),
        .rd(probe ? test_data[8] : rd), .wr(probe ? !test_data[8] : wr),
        .wdata(probe ? test_data[7:0] : wdata), .rdata(rdata), .irq(irq),
        .stats(stats), .debug(debug), .good(good), .bad(bad), .overrun(overrun),
        .net_clk(net_clk), .rx_byte(rx_byte), .rx_step(rx_step), .rx_valid(rx_valid),
        .rx_error(rx_error), .tx_byte(tx_byte), .tx_valid(tx_valid), .tx_step(tx_step)
    );
endmodule
