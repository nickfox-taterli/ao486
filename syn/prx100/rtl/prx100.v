module prx100 (
    input wire clk50,
    output wire [7:0] led,
    inout wire hdmi_scl, hdmi_sda,
    output wire hdmi_clk, hdmi_hs, hdmi_vs, hdmi_de,
    output wire [23:0] hdmi_d,

    output wire [13:0] ddr3_addr,
    output wire [2:0] ddr3_ba,
    output wire ddr3_ras_n, ddr3_cas_n, ddr3_we_n, ddr3_reset_n,
    output wire [0:0] ddr3_ck_p, ddr3_ck_n, ddr3_cke, ddr3_odt,
    output wire [1:0] ddr3_dm,
    inout wire [1:0] ddr3_dqs_p, ddr3_dqs_n,
    inout wire [15:0] ddr3_dq
);
    wire sys100, ref200, clk, pixel_clk, locked, video_locked;
    clocks genclk (
        .clk50(clk50), .sys100(sys100), .ref200(ref200), .pc_clk(clk),
        .pixel_clk(pixel_clk), .locked(locked), .video_locked(video_locked)
    );

    wire configured;
    wire [4:0] i2c_index;
    adv7511 setup_video (
        .clk50(clk50), .scl(hdmi_scl), .sda(hdmi_sda),
        .ready(configured), .index(i2c_index)
    );
    hdmi video (
        .clk(pixel_clk), .bars(1'b1), .rgb(24'd0), .x(), .y(),
        .hdmi_clk(hdmi_clk), .hdmi_d(hdmi_d), .hdmi_hs(hdmi_hs),
        .hdmi_vs(hdmi_vs), .hdmi_de(hdmi_de)
    );

    wire ui_clk, calibrated, ui_rst;
    wire [7:0] op;
    wire [23:0] addr;
    wire [127:0] wdata, rdata;
    wire done;
    wire mem_op = op == 1 || op == 2;
    wire [6:0] status = {3'd0, video_locked, configured, locked, calibrated};
    assign led = {mem_op, status};
    host_port host (
        .clk(clk), .status(status), .op(op), .addr(addr), .wdata(wdata),
        .done(mem_op ? done : 1'b1),
        .rdata(mem_op ? rdata : {116'd0, i2c_index, status})
    );

    wire req, app_rdy, app_wdf_rdy, rd_valid;
    wire [23:0] req_line;
    wire [15:0] req_be;
    wire [127:0] req_data, rd_data;
    wire writing = |req_be;
    wire accepted = app_rdy && (!writing || app_wdf_rdy);
    wire issue = req && accepted;

    ddr_bridge bridge (
        .clk(clk), .valid(mem_op), .line(addr),
        .be(op == 2 ? 16'hffff : 16'd0), .wdata(wdata),
        .done(done), .rdata(rdata),
        .ui_clk(ui_clk), .calibrated(calibrated && !ui_rst),
        .req(req), .req_line(req_line), .req_be(req_be), .req_data(req_data),
        .accepted(accepted), .rd_valid(rd_valid), .rd_data(rd_data)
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
        .app_addr({1'b0, req_line, 3'b0}), .app_cmd({2'b0, !writing}),
        .app_en(issue), .app_rdy(app_rdy),
        .app_wdf_data(req_data), .app_wdf_mask(~req_be),
        .app_wdf_wren(issue && writing), .app_wdf_end(issue && writing),
        .app_wdf_rdy(app_wdf_rdy),
        .app_rd_data(rd_data), .app_rd_data_valid(rd_valid), .app_rd_data_end(),
        .app_sr_req(1'b0), .app_ref_req(1'b0), .app_zq_req(1'b0),
        .app_sr_active(), .app_ref_ack(), .app_zq_ack()
    );
endmodule
