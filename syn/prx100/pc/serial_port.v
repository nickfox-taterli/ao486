// 给调试主机留一个 COM1. 接收走 IRQ4, 发送直接进队列, 打印时不用等串口线.
module serial_port (
    input wire clk, rst_n,
    input wire [15:0] port,
    input wire rd, wr,
    input wire [7:0] wdata,
    output reg [7:0] rdata,
    output wire irq,
    input wire put, take,
    input wire [7:0] rx_data,
    output wire [31:0] console
);
    wire select_com = port[15:3] == 13'h7f;
    wire [2:0] index = port[2:0];
    reg [7:0] lcr, mcr, scratch;
    reg [3:0] ier;
    reg [15:0] divisor;
    reg fifo_mode, tx_irq, overflow;
    wire dlab = lcr[7];
    wire loopback = mcr[4];
    wire [7:0] rx, tx;
    wire rx_empty, rx_full, tx_empty, tx_full;
    wire [13:0] tx_used;
    wire receive = select_com && rd && !dlab && index == 0;
    wire send = select_com && wr && !dlab && index == 0;
    wire debug_out = wr && (port == 16'he9 || port == 16'h402 || port == 16'h8888);
    wire clear_rx = select_com && wr && index == 2 && wdata[1];
    wire rx_irq = ier[0] && !rx_empty;
    wire tx_int = ier[1] && tx_irq;
    assign irq = mcr[3] && (rx_irq || tx_int);
    assign console = {6'd0, rx_full, overflow, tx_full, tx_used, !tx_empty, tx};

    simple_fifo #(.width(8), .widthu(14)) output_fifo (
        .clk(clk), .rst_n(rst_n), .sclr(1'b0), .data(wdata),
        .wrreq((send && !loopback) || debug_out), .rdreq(take),
        .empty(tx_empty), .full(tx_full), .usedw(tx_used), .q(tx)
    );
    simple_fifo #(.width(8), .widthu(8)) input_fifo (
        .clk(clk), .rst_n(rst_n), .sclr(clear_rx), .data(loopback ? wdata : rx_data),
        .wrreq(loopback ? send : put), .rdreq(receive),
        .empty(rx_empty), .full(rx_full), .usedw(), .q(rx)
    );

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            lcr <= 0;
            mcr <= 0;
            scratch <= 0;
            ier <= 0;
            divisor <= 1;
            fifo_mode <= 0;
            tx_irq <= 0;
            overflow <= 0;
            rdata <= 8'hff;
        end else begin
            if ((send || debug_out) && tx_full) overflow <= 1;
            if (select_com && wr) case (index)
                0: if (dlab) divisor[7:0] <= wdata;
                   else tx_irq <= 1;
                1: if (dlab) divisor[15:8] <= wdata;
                   else begin
                       ier <= wdata[3:0];
                       if (wdata[1] && !ier[1]) tx_irq <= 1;
                   end
                2: fifo_mode <= wdata[0];
                3: lcr <= wdata;
                4: mcr <= wdata;
                7: scratch <= wdata;
            endcase
            if (select_com && rd) case (index)
                0: rdata <= dlab ? divisor[7:0] : rx_empty ? 8'd0 : rx;
                1: rdata <= dlab ? divisor[15:8] : {4'd0, ier};
                2: begin
                    rdata <= {{2{fifo_mode}}, rx_irq ? 6'h04 : tx_int ? 6'h02 : 6'h01};
                    if (!rx_irq) tx_irq <= 0;
                end
                3: rdata <= lcr;
                4: rdata <= mcr;
                5: rdata <= {7'b0110000, !rx_empty};
                6: rdata <= loopback ? {mcr[3:2], mcr[0], mcr[1], 4'd0} : 8'hb0;
                7: rdata <= scratch;
            endcase
        end
    end
endmodule
