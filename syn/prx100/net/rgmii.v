// 板上的 LED2 和 RXD1 都上拉了, RTL8211E 在收发两个方向都加了时钟延时.
// 跟随 PHY 的 RXC, 千兆时一拍一个字节, 百兆和十兆时两拍拼一个字节.
module prx_rgmii (
    input wire ref200, locked,
    output wire calibrated,
    input wire eth_rxc, eth_rx_ctl,
    input wire [3:0] eth_rxd,
    output wire eth_txc, eth_tx_ctl,
    output wire [3:0] eth_txd,
    input wire slow,
    output wire net_clk,
    output wire [7:0] rx_byte,
    output wire rx_step, rx_valid, rx_error,
    input wire [7:0] tx_byte,
    input wire tx_valid,
    output wire tx_step
);
    wire clock_in, capture;
    IBUF rxc (.I(eth_rxc), .O(clock_in));
    // RXC 先用本地时钟采样. 直接让 IDDR 等 BUFG, 时钟会比数据晚到约 3 ns.
    BUFIO sampling_clock (.I(clock_in), .O(capture));
    BUFR #(.BUFR_DIVIDE("BYPASS")) regional_clock (
        .I(clock_in), .CE(1'b1), .CLR(1'b0), .O(net_clk)
    );
    wire [4:0] input_ddr = {eth_rx_ctl, eth_rxd};
    // 五路输入都在同一个时钟区. REFCLK 稳定后再复位 32 拍, 让延时校准跟上温度变化.
    reg [5:0] startup = 0;
    always @(posedge ref200) begin
        if (!locked) startup <= 0;
        else if (!startup[5]) startup <= startup + 1'b1;
    end
    (* IODELAY_GROUP="prx_eth" *) IDELAYCTRL calibration (
        .REFCLK(ref200), .RST(!startup[5]), .RDY(calibrated)
    );
    wire [4:0] rise, fall;
    wire [4:0] output_ddr;
    assign {eth_tx_ctl, eth_txd} = output_ddr;
    (* ASYNC_REG = "TRUE" *) reg [1:0] media = 0;
    reg tx_half = 0;
    wire mii = media[1];
    prx_rx_octet align (
        .clk(net_clk), .mii(mii), .rise(rise), .fall(fall), .rx_byte(rx_byte),
        .rx_step(rx_step), .rx_valid(rx_valid), .rx_error(rx_error)
    );
    assign tx_step = !mii || tx_half;

    always @(posedge net_clk) begin
        media <= {media[0], slow};
        tx_half <= mii && !tx_half;
    end
    wire [4:0] first = {tx_valid, mii && tx_half ? tx_byte[7:4] : tx_byte[3:0]};
    wire [4:0] second = mii ? first : {tx_valid, tx_byte[7:4]};
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) forward_clock (
        .C(net_clk), .D1(1'b1), .D2(1'b0), .CE(1'b1), .R(1'b0), .S(1'b0), .Q(eth_txc)
    );
    genvar i;
    generate for (i=0; i<5; i=i+1) begin : pins
        wire tap;
        (* IODELAY_GROUP="prx_eth" *) IDELAYE2 #(
            .DELAY_SRC("IDATAIN"), .IDELAY_TYPE("FIXED"), .IDELAY_VALUE(11),
            .HIGH_PERFORMANCE_MODE("TRUE"), .REFCLK_FREQUENCY(200.0)
        ) delay_data (
            .IDATAIN(input_ddr[i]), .DATAOUT(tap), .DATAIN(1'b0), .C(1'b0), .CE(1'b0),
            .CINVCTRL(1'b0), .CNTVALUEIN(5'd0), .CNTVALUEOUT(), .INC(1'b0), .LD(1'b0), .LDPIPEEN(1'b0), .REGRST(1'b0)
        );
        IDDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")) rx (
            .C(capture), .D(tap), .CE(1'b1), .R(1'b0), .S(1'b0),
            .Q1(rise[i]), .Q2(fall[i])
        );
        ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) tx (
            .C(net_clk), .D1(first[i]), .D2(second[i]), .CE(1'b1),
            .R(1'b0), .S(1'b0), .Q(output_ddr[i])
        );
    end endgenerate
endmodule

// 十兆实测同一帧会比百兆多一拍 5. 用前导码末尾的 D 定字节边界,
// 后面的数据即使有连续的 55 和 D5 也不能再改相位.
module prx_rx_octet (
    input wire clk, mii,
    input wire [4:0] rise, fall,
    output wire [7:0] rx_byte,
    output wire rx_step, rx_valid, rx_error
);
    reg half = 0, preamble = 1, low_error = 0;
    reg [3:0] low = 0;
    wire sfd = preamble && rise[3:0] == 4'hd;
    wire error_now = rise[4] ^ fall[4];
    assign rx_byte = mii ? {rise[3:0],low} : {fall[3:0],rise[3:0]};
    assign rx_step = !mii || !rise[4] || half || sfd;
    assign rx_valid = rise[4];
    assign rx_error = error_now || (mii && half && (low_error || !rise[4]));
    always @(posedge clk) begin
        half <= mii && rise[4] && !half && !sfd;
        preamble <= !mii || !rise[4] || (preamble && rise[3:0] == 5);
        low <= rise[3:0];
        low_error <= error_now;
    end
endmodule
