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
    input wire [63:0] usb_keys,
    input wire [23:0] usb_mouse,
    input wire keys_valid, mouse_valid,
    input wire [7:0] event_data,
    output wire key_full, mouse_full, mouse_enabled
);
    wire key_valid, key_ready, key_cmd;
    wire mouse_avail, mouse_ready, mouse_cmd;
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
        .mouse_data(mouse_data), .mouse_valid(mouse_avail), .mouse_ready(mouse_ready), .mouse_cmd(mouse_cmd)
    );
    wire put_key, put_mouse;
    wire [7:0] k_byte, m_byte;
    hid_set2 input_mux (
        .clk(clk), .rst_n(rst_n), .keys(usb_keys), .mouse(usb_mouse),
        .keys_valid(keys_valid), .mouse_valid(mouse_valid),
        .key_full(key_full), .mouse_full(mouse_full), .mouse_enabled(mouse_enabled),
        .host_key(key_push), .host_mouse(mouse_push), .host_byte(event_data),
        .key_push(put_key), .mouse_push(put_mouse), .key_data(k_byte), .mouse_data(m_byte)
    );
    ps2_device keyb (
        .clk(clk), .rst_n(rst_n), .cmd(key_cmd), .value(wdata),
        .data(key_data), .valid(key_valid), .ready(key_ready),
        .push(put_key), .event_data(k_byte), .almost_full(key_full), .enabled()
    );
    ps2_device #(.MOUSE(1)) mouse (
        .clk(clk), .rst_n(rst_n), .cmd(mouse_cmd), .value(wdata),
        .data(mouse_data), .valid(mouse_avail), .ready(mouse_ready),
        .push(put_mouse), .event_data(m_byte), .almost_full(mouse_full), .enabled(mouse_enabled)
    );
endmodule
