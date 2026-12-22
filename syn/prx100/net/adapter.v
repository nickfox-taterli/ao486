// PC 只看见标准 ISA 寄存器. 帧进出网线, 以及在包内存和环形队列间搬运, 都不用 CPU 干预.
module prx_adapter #(
    parameter STARTUP = 1
) (
    input wire clk, rst_n, boot,
    input wire [14:0] boot_addr,
    output wire [8:0] boot_data,
    input wire [4:0] port,
    input wire rd, wr,
    input wire [7:0] wdata,
    output wire [7:0] rdata,
    output wire irq,
    output wire [127:0] stats, debug,
    output wire [15:0] good, bad, overrun,

`ifdef PRX_PACKED
    input wire loading, load_pop,
    input wire [10:0] load_addr,
    output wire load_ready,
    output wire [7:0] load_byte,
`endif
    input wire net_clk,
    input wire [7:0] rx_byte,
    input wire rx_step, rx_valid, rx_error,
    output wire [7:0] tx_byte,
    output wire tx_valid,
    input wire tx_step
);
    wire [13:0] isa_addr, dma_addr, frame_addr, save_addr;
    wire [7:0] isa_in, dma_in, isa_out, dma_out, tx_data, rx_data, save_data;
    wire isa_wr, dma_wr, save, tx_write, tx_start, loopback, tx_done, rx_ready, rx_pop;
    wire [10:0] tx_addr, tx_length, rx_addr;
    // 解压完成前不让收包端改启动 ROM. 开始接收前先让复位条件在源端稳定一拍.
`ifdef PRX_PACKED
    // 装盘时 NIC 一直复位. 只借走收包槽的读口, 不碰发送缓存.
    wire borrow = loading;
    wire pop = borrow ? load_pop : rx_pop;
    wire [10:0] index = borrow ? load_addr : rx_addr;
    assign load_ready = rx_ready;
    assign load_byte = rx_data;
`else
    wire borrow = 1'b0;
    wire pop = rx_pop;
    wire [10:0] index = rx_addr;
`endif
    reg hold_rx = 1;
    always @(posedge clk) hold_rx <= (!rst_n && !borrow) || boot;
    (* ASYNC_REG = "TRUE" *) reg [1:0] held = 3;
    always @(posedge net_clk) held <= {held[0], hold_rx};

    prx_ne2000 nic (
        .clk(clk), .rst_n(rst_n && !boot), .port(port), .rd(rd), .wr(wr), .wdata(wdata),
        .rdata(rdata), .irq(irq), .stats(stats), .debug(debug),
        .isa_addr(isa_addr), .isa_wr(isa_wr), .isa_in(isa_in), .isa_out(isa_out),
        .dma_addr(dma_addr), .dma_wr(dma_wr), .dma_in(dma_in), .dma_out(dma_out),
        .tx_write(tx_write), .tx_addr(tx_addr), .tx_data(tx_data), .tx_length(tx_length),
        .tx_start(tx_start), .loopback(loopback), .tx_done(tx_done),
        .rx_ready(rx_ready), .rx_pop(rx_pop), .rx_addr(rx_addr), .rx_data(rx_data)
    );

    prx_packet_ram #(.STARTUP(STARTUP)) packets (
        .clk(clk), .boot(boot), .boot_addr(boot_addr), .boot_data(boot_data),
        .isa_addr(isa_addr), .isa_wr(isa_wr), .isa_in(isa_in), .isa_out(isa_out),
        .dma_addr(dma_addr), .dma_wr(dma_wr), .dma_in(dma_in), .dma_out(dma_out),
        .frame_addr(frame_addr), .frame_data(rx_data),
        .net_clk(net_clk), .save(save && !held[1]), .save_addr(save_addr), .save_data(save_data)
    );

    prx_mac mac (
        .clk(clk), .tx_write(tx_write), .tx_addr(tx_addr), .tx_data(tx_data),
        .tx_length(tx_length), .tx_start(tx_start), .loopback(loopback), .tx_done(tx_done),
        .rx_ready(rx_ready), .rx_pop(pop), .rx_addr(index), .frame_addr(frame_addr),
        .save(save), .save_addr(save_addr), .save_data(save_data),
        .good(good), .bad(bad), .overrun(overrun),
        .net_clk(net_clk), .rx_byte(rx_byte), .rx_step(rx_step), .rx_valid(rx_valid && !held[1]),
        .rx_error(rx_error), .tx_byte(tx_byte), .tx_valid(tx_valid), .tx_step(tx_step)
    );
endmodule
