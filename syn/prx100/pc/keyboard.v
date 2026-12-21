// 主机和板上键鼠共用下面两条队列, 原 8042 负责命令字, A20, 复位和 IRQ.
module keyboard (
    input wire clk, rst_n,
    input wire [15:0] port,
    input wire rd, wr,
    input wire [7:0] wdata,
    output wire [7:0] rdata,
    input wire [7:0] speaker,
    output wire irq1, irq12, a20, reset_n,
    input wire key_push, mouse_push,
    input wire [7:0] event_data,
    output wire key_full, mouse_full, mouse_enabled
);
    wire key_valid, key_ready, key_cmd;
    wire mouse_valid, mouse_ready, mouse_cmd;
    wire [7:0] key_data, mouse_data;
    wire [7:0] data, sys_data;
    wire sel = port[15:3] == 13'hc;
    wire sys = port[15:4] == 12'h009;
    assign rdata = sys ? sys_data : data;
    ps2 kbc (
        .clk(clk), .rst_n(rst_n),
        .irq_keyb(irq1), .irq_mouse(irq12),
        .io_address(port[2:0]), .io_read(rd && sel), .io_write(wr && sel),
        .io_writedata(wdata), .io_readdata(data),
        .sysctl_address(port[3:0]), .sysctl_read(rd && sys), .sysctl_write(wr && sys),
        .sysctl_writedata(wdata), .sysctl_readdata(sys_data),
        .speaker_61h_read(), .speaker_61h_write(), .speaker_61h_writedata(),
        .speaker_61h_readdata(speaker), .output_a20_enable(a20), .output_reset_n(reset_n),
        .key_data(key_data), .key_valid(key_valid), .key_ready(key_ready), .key_cmd(key_cmd),
        .mouse_data(mouse_data), .mouse_valid(mouse_valid), .mouse_ready(mouse_ready), .mouse_cmd(mouse_cmd)
    );
    ps2_device keyb (
        .clk(clk), .rst_n(rst_n), .cmd(key_cmd), .value(wdata),
        .data(key_data), .valid(key_valid), .ready(key_ready),
        .push(key_push), .event_data(event_data), .almost_full(key_full), .enabled()
    );
    ps2_device #(.MOUSE(1)) mouse (
        .clk(clk), .rst_n(rst_n), .cmd(mouse_cmd), .value(wdata),
        .data(mouse_data), .valid(mouse_valid), .ready(mouse_ready),
        .push(mouse_push), .event_data(event_data), .almost_full(mouse_full), .enabled(mouse_enabled)
    );
endmodule
