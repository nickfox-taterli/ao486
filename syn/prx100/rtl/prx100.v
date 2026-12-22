module prx100 #(
    parameter integer PC_DIV = 22
) (
    input wire clk50,
    output wire [7:0] led,
    input wire usb_tx,
    output wire usb_rx, usb_rst,
    inout wire hdmi_scl, hdmi_sda,
    output wire hdmi_clk, hdmi_hs, hdmi_vs, hdmi_de,
    output wire [23:0] hdmi_d,
`ifdef PRX_ETHERNET
    input wire eth_rxc, eth_rx_ctl,
    input wire [3:0] eth_rxd,
    output wire eth_txc, eth_tx_ctl,
    output wire [3:0] eth_txd,
    output wire eth_reset_n, eth_mdc,
    inout wire eth_mdio,
`endif

    output wire [13:0] ddr3_addr,
    output wire [2:0] ddr3_ba,
    output wire ddr3_ras_n, ddr3_cas_n, ddr3_we_n, ddr3_reset_n,
    output wire [0:0] ddr3_ck_p, ddr3_ck_n, ddr3_cke, ddr3_odt,
    output wire [1:0] ddr3_dm,
    inout wire [1:0] ddr3_dqs_p, ddr3_dqs_n,
    inout wire [15:0] ddr3_dq
);
    wire sys100, ref200, clk, pixel_clk, locked, video_locked;
    clocks #(.PC_DIV(PC_DIV)) genclk (
        .clk50(clk50), .sys100(sys100), .ref200(ref200), .pc_clk(clk),
        .pixel_clk(pixel_clk), .locked(locked), .video_locked(video_locked)
    );

    wire configured;
    wire [4:0] i2c_index;
    adv7511 setup_video (
        .clk50(clk50), .scl(hdmi_scl), .sda(hdmi_sda),
        .ready(configured), .index(i2c_index)
    );
    wire ui_clk, calibrated, ui_rst;
    wire ready = calibrated && !ui_rst;
    // 组合条件先在自己的时钟域里锁一拍, 别把短毛刺送给另一个时钟.
    reg boot_ready = 0;
    always @(posedge ui_clk) boot_ready <= ready;
    wire loading;
    wire [7:0] jtag_op, boot_op;
    wire [23:0] jtag_addr, boot_addr;
    wire [127:0] jtag_data, boot_data;
    wire [127:0] rdata;
    wire done;
`ifdef PRX_PACKED
    wire load_allowed, load_busy, load_pop, load_ready;
    wire [7:0] load_byte, load_op;
    wire [10:0] load_addr;
    wire [23:0] load_line;
    wire [127:0] load_data, load_info;
    wire load_reg = (jtag_op == 3 || jtag_op == 4) && jtag_addr == 16;
    prx_net_load loader (
        .clk(clk), .allowed(!loading && load_allowed),
        .command(!loading && load_reg && jtag_op == 4), .params(jtag_data),
        .info(load_info), .busy(load_busy), .rx_ready(load_ready),
        .rx_data(load_byte), .rx_addr(load_addr), .rx_pop(load_pop),
        .op(load_op), .addr(load_line), .wdata(load_data), .done(done), .rdata(rdata)
    );
    // 网口接管期间, 下载器仍能随时读进度和撤销. 其它命令都不进 PC.
    wire [7:0] op = loading ? boot_op : load_busy ? load_op : jtag_op;
    wire [23:0] addr = loading ? boot_addr : load_busy ? load_line : jtag_addr;
    wire [127:0] wdata = loading ? boot_data : load_busy ? load_data : jtag_data;
    wire [127:0] response = load_reg ? load_info : load_busy ? 0 : rdata;
    wire complete = load_busy || done;
`else
    wire [7:0] op = loading ? boot_op : jtag_op;
    wire [23:0] addr = loading ? boot_addr : jtag_addr;
    wire [127:0] wdata = loading ? boot_data : jtag_data;
    wire [127:0] response = rdata;
    wire complete = done;
`endif
    wire [2:0] indicators;
    reg [2:0] pc_flags = 0;
    always @(posedge clk) pc_flags <= indicators;
    wire [6:0] status = {pc_flags, video_locked, configured, locked, calibrated};
    assign led = ~{loading || jtag_op != 0, status};
    assign usb_rx = 1'b1;
    assign usb_rst = !locked || loading;
    host_port host (
        .clk(clk), .status(status), .op(jtag_op), .addr(jtag_addr), .wdata(jtag_data),
        .done(loading || complete), .rdata(loading ? 128'h80000000 : response)
    );
`ifdef PRX_ETHERNET
    wire [14:0] shared_addr;
    wire [8:0] shared_q;
`endif
    autoboot startup (
`ifdef PRX_ETHERNET
        .shared_addr(shared_addr), .shared_q(shared_q),
`endif
        .clk(clk), .calibrated(boot_ready), .busy(loading), .op(boot_op),
        .addr(boot_addr), .wdata(boot_data), .done(done), .rdata(rdata)
    );

    wire mem_valid, mem_done, frame, active, force_bars, running;
    reg select_bars = 1;
    always @(posedge clk) select_bars <= force_bars;
    wire [23:0] mem_line, rgb;
    wire [15:0] mem_be;
    wire [127:0] mem_wdata, mem_rdata, video_status;
`ifdef PRX_ETHERNET
    wire net_enabled, net_rd, net_wr, net_irq;
    wire [4:0] net_port;
    wire [7:0] net_write, net_read;
    wire [127:0] net_phy, net_stats, net_debug;
    prx_ethernet ethernet (
        .clk(clk), .ref200(ref200), .locked(locked), .boot(loading),
        .boot_addr(shared_addr), .boot_data(shared_q), .enabled(net_enabled), .running(running),
`ifdef PRX_PACKED
        .loading(load_busy), .load_pop(load_pop), .load_addr(load_addr),
        .load_ready(load_ready), .load_byte(load_byte),
`endif
        .port(net_port), .rd(net_rd), .wr(net_wr), .wdata(net_write), .rdata(net_read), .irq(net_irq),
        .test(op == 4 && addr[23:5] == 19'h20), .test_addr(addr[4:0]), .test_data(wdata[8:0]),
        .phy(net_phy), .stats(net_stats), .debug(net_debug),
        .eth_rxc(eth_rxc), .eth_rx_ctl(eth_rx_ctl), .eth_rxd(eth_rxd),
        .eth_txc(eth_txc), .eth_tx_ctl(eth_tx_ctl), .eth_txd(eth_txd),
        .eth_reset_n(eth_reset_n), .eth_mdc(eth_mdc), .eth_mdio(eth_mdio)
    );
`endif
    pc #(.SYS_HZ(1000000000 / PC_DIV), .FONT_FILE("../../../rtl/soc/vga/vga_font.bin")) computer (
        .clk(clk), .usb_tx(usb_tx), .op(op), .addr(addr), .wdata(wdata), .host_done(done), .host_data(rdata),
        .mem_valid(mem_valid), .mem_line(mem_line), .mem_be(mem_be), .mem_wdata(mem_wdata),
        .mem_done(mem_done), .mem_rdata(mem_rdata),
        .frame(frame), .active(active), .rgb(rgb), .video_status(video_status),
`ifdef PRX_ETHERNET
        .net_enabled(net_enabled), .net_port(net_port), .net_rd(net_rd), .net_wr(net_wr),
        .net_write(net_write), .net_read(net_read), .net_irq(net_irq),
        .net_phy(net_phy), .net_stats(net_stats), .net_debug(net_debug),
`endif
`ifdef PRX_PACKED
        .load_allowed(load_allowed),
`endif
        .bars(force_bars), .running(running), .indicators(indicators)
    );

    wire req, accepted, rd_valid;
    wire [23:0] req_line;
    wire [15:0] req_be;
    wire [127:0] req_data, rd_data;
    ddr_bridge bridge (
        .clk(clk), .valid(mem_valid), .line(mem_line), .be(mem_be), .wdata(mem_wdata),
        .done(mem_done), .rdata(mem_rdata),
        .ui_clk(ui_clk), .calibrated(ready),
        .req(req), .req_line(req_line), .req_be(req_be), .req_data(req_data),
        .accepted(accepted), .rd_valid(rd_valid), .rd_data(rd_data)
    );

    wire write_req, read_req, write_accept, read_accept, read_valid, bars;
    wire [23:0] write_line, read_line, pixel;
    wire [127:0] write_data;
    wire [10:0] x;
    wire [9:0] y;
    scanout screen (
        .clk(clk), .running(running), .frame(frame), .active(active), .rgb(rgb), .stats(video_status),
        .ui_clk(ui_clk), .write_req(write_req), .write_line(write_line), .write_data(write_data),
        .write_accept(write_accept), .read_req(read_req), .read_line(read_line),
        .read_accept(read_accept), .read_valid(read_valid), .read_data(rd_data),
        .pixel_clk(pixel_clk), .x(x), .y(y), .force_bars(select_bars), .bars(bars), .pixel(pixel)
    );
    hdmi video (
        .clk(pixel_clk), .bars(bars), .rgb(pixel), .x(x), .y(y),
        .hdmi_clk(hdmi_clk), .hdmi_d(hdmi_d), .hdmi_hs(hdmi_hs),
        .hdmi_vs(hdmi_vs), .hdmi_de(hdmi_de)
    );

    wire app_rdy, app_wdf_rdy, app_rd_data_valid, issue, writing;
    wire [23:0] line;
    wire [15:0] be;
    wire [127:0] data;
    ddr_mux arbiter (
        .ui_clk(ui_clk), .ready(ready), .req(req), .req_line(req_line),
        .req_be(req_be), .req_data(req_data), .accepted(accepted), .rd_valid(rd_valid),
        .write_req(write_req), .write_line(write_line), .write_data(write_data),
        .write_accept(write_accept), .read_req(read_req), .read_line(read_line),
        .read_accept(read_accept), .read_valid(read_valid),
        .app_rdy(app_rdy), .app_wdf_rdy(app_wdf_rdy), .app_rd_data_valid(app_rd_data_valid),
        .app_en(issue), .app_write(writing), .line(line), .be(be), .data(data)
    );

    // MIG 按 16 位字寻址. 一次 BL8 正好对应 128 位, 掩码和字节使能极性相反.
    ddr3_intf dram (
        .sys_clk_i(sys100), .clk_ref_i(ref200), .sys_rst(locked),
        .ui_clk(ui_clk), .ui_clk_sync_rst(ui_rst), .init_calib_complete(calibrated),
        .ddr3_addr(ddr3_addr), .ddr3_ba(ddr3_ba), .ddr3_reset_n(ddr3_reset_n),
        .ddr3_cas_n(ddr3_cas_n), .ddr3_ras_n(ddr3_ras_n), .ddr3_we_n(ddr3_we_n),
        .ddr3_ck_p(ddr3_ck_p), .ddr3_ck_n(ddr3_ck_n), .ddr3_cke(ddr3_cke),
        .ddr3_dm(ddr3_dm), .ddr3_odt(ddr3_odt), .ddr3_dq(ddr3_dq),
        .ddr3_dqs_p(ddr3_dqs_p), .ddr3_dqs_n(ddr3_dqs_n),
        .app_addr({1'b0, line, 3'b0}), .app_cmd({2'b0, !writing}),
        .app_en(issue), .app_rdy(app_rdy),
        .app_wdf_data(data), .app_wdf_mask(~be),
        .app_wdf_wren(issue && writing), .app_wdf_end(issue && writing),
        .app_wdf_rdy(app_wdf_rdy),
        .app_rd_data(rd_data), .app_rd_data_valid(app_rd_data_valid), .app_rd_data_end(),
        .app_sr_req(1'b0), .app_ref_req(1'b0), .app_zq_req(1'b0),
        .app_sr_active(), .app_ref_ack(), .app_zq_ack()
    );
endmodule
