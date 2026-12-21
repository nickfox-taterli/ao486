// HDMI 读一行时尽量连续发命令. PC 最多让出 32 个界面时钟, 给下载器的应答留够时间.
module ddr_mux (
    input wire ui_clk, ready,
    input wire req,
    input wire [23:0] req_line,
    input wire [15:0] req_be,
    input wire [127:0] req_data,
    output wire accepted, rd_valid,

    input wire write_req, read_req,
    input wire [23:0] write_line, read_line,
    input wire [127:0] write_data,
    output wire write_accept, read_accept, read_valid,

    input wire app_rdy, app_wdf_rdy, app_rd_data_valid,
    output wire app_en, app_write,
    output reg [23:0] line,
    output reg [15:0] be,
    output reg [127:0] data
);
    reg pending = 0, video = 0;
    reg [5:0] delay_count = 0;
    wire full, from_video;
    wire room = ready && (!pending || app_en);
    wire grant_pc = req && (!read_req || delay_count[5]);
    assign accepted = room && grant_pc;
    assign read_accept = room && !grant_pc && read_req;
    assign write_accept = room && !req && !read_req && write_req;
    always @(posedge ui_clk) begin
        if (!req || accepted || !ready)
            delay_count <= 0;
        else if (!delay_count[5])
            delay_count <= delay_count + 1'b1;
        if (!ready)
            pending <= 0;
        else if (room) begin
            pending <= req || read_req || write_req;
            video <= !grant_pc;
            line <= grant_pc ? req_line : read_req ? read_line : write_line;
            be <= grant_pc ? req_be : {16{!read_req}};
            data <= grant_pc ? req_data : write_data;
        end
    end

    // 写命令和数据同时进 MIG. 读应答有先后顺序, 每笔只需记一位去向.
    assign app_write = |be;
    assign app_en = ready && pending && app_rdy && (app_write ? app_wdf_rdy : !full);
    simple_fifo #(.width(1), .widthu(6)) tags (
        .clk(ui_clk), .rst_n(ready), .sclr(1'b0),
        .rdreq(app_rd_data_valid), .wrreq(app_en && !app_write), .data(video),
        .q(from_video), .empty(), .usedw(), .full(full)
    );
    assign rd_valid = app_rd_data_valid && !from_video;
    assign read_valid = app_rd_data_valid && from_video;
endmodule
