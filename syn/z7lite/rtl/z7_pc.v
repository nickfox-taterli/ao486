// PS 写 1 放开 CPU. 复位期间 GP0 仍然能读到版本号和状态.
module z7_pc #(parameter DIVIDER=27) (
    input clk, input rst_n,
`ifdef AO486_HP
    output [62:0] ddr_req, input [35:0] ddr_rsp,
`endif
    input [3:0] rd_reg, output reg [31:0] rd_data,
    input wr_en, input [3:0] wr_reg, input [31:0] wr_data
);
    reg run;
    reg [7:0] vector;
    reg pending, accepted;
    wire done;
    wire [127:0] trace;
    wire [31:0] reply;
`ifdef AO486_HP
    wire [31:0] ps_answer, ps_count, point;
    wire row_busy;
    // 复位中的 CPU 用不到访存回包, 让 PS 暂借这几个寄存器做一行定点运算.
    escape_row draw(.clk(clk), .reset(!rst_n || run || (wr_en && wr_reg==10)),
        .wr_en(wr_en), .wr_reg(wr_reg), .wr_data(wr_data), .busy(row_busy), .result(point));
    wire video_dirty, video_saved, ps_ready;
    wire [5:0] video_first, video_last;
    z7_io ports(.clk(clk), .rst_n(rst_n), .run(run),
        .wr_en(wr_en), .wr_reg(wr_reg), .wr_data(wr_data),
        .answer(ps_answer), .count(ps_count), .ready(ps_ready));
    vbe_watch screen(.clk(clk), .run(run), .clear(wr_en && wr_reg==14),
        .req(ddr_req), .rsp(ddr_rsp[34:0]), .dirty(video_dirty),
        .saved(video_saved), .first(video_first), .last(video_last));
`endif
    always @(posedge clk) begin
        if(!rst_n) run <= 0;
        else if(wr_en && wr_reg == 0) run <= wr_data[0];
        // 先保持向量到应答, 再等 PS 取走. 不能漏掉一拍的 INTA.
        if(!run) begin
            accepted <= 0;
            pending <= 0;
        end else if(done) begin
            pending <= 0;
            accepted <= 1;
        end else if(wr_en && wr_reg == 4) begin
            vector <= wr_data[7:0];
            pending <= wr_data[8];
            accepted <= 0;
        end
    end

    ao486 cpu(
        .clk(clk), .rst_n(run), .trace(trace),
        .interrupt_do(pending), .interrupt_vector(vector), .interrupt_done(done),
`ifdef AO486_HP
        .ddr_req(ddr_req), .ddr_rsp(ddr_rsp),
`endif
        .host_rd_reg(rd_reg), .host_rd_data(reply),
        .host_wr_en(wr_en), .host_wr_reg(wr_reg), .host_wr_data(wr_data)
    );
    always @(*) case(rd_reg)
        0: rd_data = {reply[31:16], run, accepted, pending, reply[12:0]};
        4: rd_data = trace[31:0];
        5: rd_data = trace[63:32];
        6: rd_data = trace[95:64];
        7: rd_data = trace[127:96];
`ifdef AO486_HP
        1: rd_data = run ? reply : {24'h4d424c,7'h18,row_busy};
        2: rd_data = run ? reply : point;
        8: rd_data = 32'h5a374104;
        // PL 核复位时才允许 PS 用这个接口. 10 号寄存器的标记也用来区分旧位流.
        10: rd_data = run ? reply : 32'h3031375a;
        11: rd_data = run ? reply : ps_answer;
        12: rd_data = run ? reply : ps_count;
        13: rd_data = run ? reply : {31'd0,ps_ready};
        // 最低位由顶层接 HP0 忙信号. CPU 停下时保留旧版寄存器的读法.
        14: rd_data = run ? {16'h5642,1'b1,video_last,video_first,video_saved,video_dirty,1'b0} : 0;
        15: rd_data = 1000000000/DIVIDER;
`else
        8: rd_data = 32'h5a374102;
`endif
        default: rd_data = reply;
    endcase
endmodule
