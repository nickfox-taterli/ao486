// 板上已有 PS Linux. 这里保留网口, 用 GP0 传递 x86 请求和回复.
module z7_top #(
    parameter integer HP_DIV = 27
) (
    inout [53:0] MIO, inout PS_SRSTB, PS_CLK, PS_PORB,
    inout DDR_CAS_n, DDR_CKE, DDR_Clk_n, DDR_Clk, DDR_CS_n, DDR_DRSTB, DDR_ODT,
    inout DDR_RAS_n, DDR_WEB, DDR_VRN, DDR_VRP,
    inout [2:0] DDR_BankAddr, inout [14:0] DDR_Addr,
    inout [3:0] DDR_DM, inout [31:0] DDR_DQ, inout [3:0] DDR_DQS_n, DDR_DQS,
    input [3:0] eth_rxd, input eth_rx_clk, eth_rx_dv, eth_tx_clk,
    output [3:0] eth_txd, output eth_tx_en, eth_mdc, eth_resetn, inout eth_mdio
);
    wire fclk, resetn, clk, locked, raw, fb;
    // FCLK0 是 100 MHz. CPU, GP0 和 HP0 共用同一条分频后的时钟.
`ifdef AO486_HP
    localparam DIVIDER = HP_DIV;
`else
    localparam DIVIDER = 30;
`endif
    PLLE2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10), .CLKOUT0_DIVIDE(DIVIDER))
        pll(.CLKIN1(fclk), .CLKFBIN(fb), .CLKFBOUT(fb), .RST(!resetn),
            .PWRDWN(1'b0), .CLKOUT0(raw), .LOCKED(locked));
    BUFG g(.I(raw), .O(clk));
    (* ASYNC_REG = "TRUE" *) reg [2:0] sync = 0;
    always @(posedge clk or negedge locked)
        if(!locked) sync <= 0;
        else sync <= {sync[1:0], 1'b1};
    wire rst_n = sync[2];

    wire [5:0] gpio;
    wire mdio_i, mdio_o, mdio_t;
    wire [7:0] txd;
    assign eth_txd = txd[3:0];
    assign eth_resetn = gpio[4];
    IOBUF phy(.IO(eth_mdio), .I(mdio_o), .O(mdio_i), .T(mdio_t));

    wire arvalid, arready, rvalid, rready, rlast;
    wire awvalid, awready, wvalid, wready, wlast, bvalid, bready;
    wire [1:0] rresp, bresp;
    wire [3:0] wstrb, arlen, awlen;
    wire [11:0] arid, rid, awid, bid;
    wire [31:0] araddr, rdata, awaddr, wdata;
`ifdef AO486_HP
    wire [62:0] ddr_req;
    wire [35:0] ddr_rsp;
    wire [31:0] ra, wa, rd, wd;
    wire [3:0] ws;
    wire [1:0] rr, br;
    wire rav, rar, rv, rdy, rl, wav, war, wv, wr, bv, byr, active;
    hp_master hp(
        .clk(clk), .rst_n(rst_n), .req(ddr_req), .rsp(ddr_rsp), .busy(active),
        .arvalid(rav), .arready(rar), .araddr(ra),
        .rvalid(rv), .rready(rdy), .rdata(rd), .rlast(rl), .rresp(rr),
        .awvalid(wav), .awready(war), .awaddr(wa),
        .wvalid(wv), .wready(wr), .wdata(wd), .wstrb(ws),
        .bvalid(bv), .bready(byr), .bresp(br)
    );
`endif
    z7_ps ps(
        .MIO(MIO), .PS_SRSTB(PS_SRSTB), .PS_CLK(PS_CLK), .PS_PORB(PS_PORB),
        .DDR_CAS_n(DDR_CAS_n), .DDR_CKE(DDR_CKE), .DDR_Clk_n(DDR_Clk_n), .DDR_Clk(DDR_Clk),
        .DDR_CS_n(DDR_CS_n), .DDR_DRSTB(DDR_DRSTB), .DDR_ODT(DDR_ODT),
        .DDR_RAS_n(DDR_RAS_n), .DDR_WEB(DDR_WEB), .DDR_VRN(DDR_VRN), .DDR_VRP(DDR_VRP),
        .DDR_BankAddr(DDR_BankAddr), .DDR_Addr(DDR_Addr), .DDR_DM(DDR_DM), .DDR_DQ(DDR_DQ),
        .DDR_DQS_n(DDR_DQS_n), .DDR_DQS(DDR_DQS),
        .FCLK_CLK0(fclk), .FCLK_RESET0_N(resetn), .GPIO_I(6'd0), .GPIO_O(gpio),
        .ENET0_GMII_TXD(txd), .ENET0_GMII_TX_EN(eth_tx_en), .ENET0_GMII_TX_CLK(eth_tx_clk),
        .ENET0_GMII_RXD({4'd0, eth_rxd}), .ENET0_GMII_RX_DV(eth_rx_dv),
        .ENET0_GMII_RX_CLK(eth_rx_clk), .ENET0_GMII_RX_ER(1'b0),
        .ENET0_GMII_COL(1'b0), .ENET0_GMII_CRS(1'b0), .ENET0_EXT_INTIN(1'b0),
        .ENET0_MDIO_MDC(eth_mdc), .ENET0_MDIO_T(mdio_t), .ENET0_MDIO_I(mdio_i), .ENET0_MDIO_O(mdio_o),
`ifdef AO486_HP
        // 沿用原工程 32 位的 HP0. ARLEN=3 代表连续读四拍, 写只有一拍.
        .S_AXI_HP0_ACLK(clk),
        .S_AXI_HP0_RDISSUECAP1_EN(1'b0), .S_AXI_HP0_WRISSUECAP1_EN(1'b0),
        .S_AXI_HP0_ARID(6'd0), .S_AXI_HP0_ARADDR(ra), .S_AXI_HP0_ARVALID(rav), .S_AXI_HP0_ARREADY(rar),
        .S_AXI_HP0_ARLEN(4'd3), .S_AXI_HP0_ARSIZE(3'd2), .S_AXI_HP0_ARBURST(2'd1),
        .S_AXI_HP0_ARLOCK(2'd0), .S_AXI_HP0_ARCACHE(4'd0), .S_AXI_HP0_ARPROT(3'd0), .S_AXI_HP0_ARQOS(4'd0),
        .S_AXI_HP0_RDATA(rd), .S_AXI_HP0_RVALID(rv), .S_AXI_HP0_RREADY(rdy),
        .S_AXI_HP0_RRESP(rr), .S_AXI_HP0_RLAST(rl),
        .S_AXI_HP0_AWID(6'd0), .S_AXI_HP0_AWADDR(wa), .S_AXI_HP0_AWVALID(wav), .S_AXI_HP0_AWREADY(war),
        .S_AXI_HP0_AWLEN(4'd0), .S_AXI_HP0_AWSIZE(3'd2), .S_AXI_HP0_AWBURST(2'd1),
        .S_AXI_HP0_AWLOCK(2'd0), .S_AXI_HP0_AWCACHE(4'd0), .S_AXI_HP0_AWPROT(3'd0), .S_AXI_HP0_AWQOS(4'd0),
        .S_AXI_HP0_WID(6'd0), .S_AXI_HP0_WLAST(1'b1), .S_AXI_HP0_WVALID(wv), .S_AXI_HP0_WREADY(wr),
        .S_AXI_HP0_WDATA(wd), .S_AXI_HP0_WSTRB(ws),
        .S_AXI_HP0_BVALID(bv), .S_AXI_HP0_BREADY(byr), .S_AXI_HP0_BRESP(br),
`endif
        .M_AXI_GP0_ACLK(clk), .M_AXI_GP0_ARVALID(arvalid), .M_AXI_GP0_ARREADY(arready),
        .M_AXI_GP0_ARADDR(araddr), .M_AXI_GP0_ARID(arid), .M_AXI_GP0_ARLEN(arlen),
        .M_AXI_GP0_RVALID(rvalid), .M_AXI_GP0_RREADY(rready), .M_AXI_GP0_RID(rid),
        .M_AXI_GP0_RDATA(rdata), .M_AXI_GP0_RRESP(rresp), .M_AXI_GP0_RLAST(rlast),
        .M_AXI_GP0_AWVALID(awvalid), .M_AXI_GP0_AWREADY(awready), .M_AXI_GP0_AWID(awid),
        .M_AXI_GP0_AWADDR(awaddr), .M_AXI_GP0_AWLEN(awlen), .M_AXI_GP0_WVALID(wvalid),
        .M_AXI_GP0_WREADY(wready), .M_AXI_GP0_WDATA(wdata), .M_AXI_GP0_WSTRB(wstrb),
        .M_AXI_GP0_WLAST(wlast), .M_AXI_GP0_BVALID(bvalid), .M_AXI_GP0_BREADY(bready),
        .M_AXI_GP0_BID(bid), .M_AXI_GP0_BRESP(bresp)
    );
    wire [3:0] rd_reg, wr_reg;
    wire [31:0] rd_data, wr_data;
    wire wr_en;
    gp_slave bus(
        .clk(clk), .rst_n(rst_n),
        .arvalid(arvalid), .arready(arready), .arid(arid), .araddr(araddr), .arlen(arlen),
        .rvalid(rvalid), .rready(rready), .rid(rid), .rdata(rdata), .rresp(rresp), .rlast(rlast),
        .awvalid(awvalid), .awready(awready), .awid(awid), .awaddr(awaddr), .awlen(awlen),
        .wvalid(wvalid), .wready(wready), .wdata(wdata), .wstrb(wstrb), .wlast(wlast),
        .bvalid(bvalid), .bready(bready), .bid(bid), .bresp(bresp),
        .rd_reg(rd_reg), .rd_data(rd_data), .wr_en(wr_en), .wr_reg(wr_reg), .wr_data(wr_data)
    );
`ifdef Z7_PROBE
    // 调通网口和 GP0 时用这个小电路先走一圈.
    reg [31:0] scratch = 0, ticks = 0;
    always @(posedge clk) begin
        ticks <= ticks + 1'b1;
        if(wr_en && wr_reg == 1) scratch <= wr_data;
    end
    assign rd_data = rd_reg == 1 ? scratch : rd_reg == 2 ? ticks : 32'h5a374750;
`else
    wire [31:0] reply;
    z7_pc #(.DIVIDER(DIVIDER)) pc(.clk(clk), .rst_n(rst_n), .rd_reg(rd_reg), .rd_data(reply),
`ifdef AO486_HP
             .ddr_req(ddr_req), .ddr_rsp(ddr_rsp),
`endif
             .wr_en(wr_en), .wr_reg(wr_reg), .wr_data(wr_data));
`ifdef AO486_HP
    assign rd_data = rd_reg==14 ? {reply[31:1],active} : reply;
`else
    assign rd_data = reply;
`endif
`endif
endmodule
