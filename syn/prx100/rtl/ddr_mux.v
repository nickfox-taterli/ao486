// PC 短请求优先. HDMI 预取一整行时, 每四个空位给 VGA 写回留一个.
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
    reg [1:0] slot = 0;
    wire full, from_video;
    wire room = ready && (!pending || app_en);
    wire select_read = read_req && (slot != 3 || !write_req);
    assign accepted = room && req;
    assign read_accept = room && !req && select_read;
    assign write_accept = room && !req && !select_read && write_req;
    always @(posedge ui_clk) begin
        if (!ready)
            pending <= 0;
        else if (room) begin
            pending <= req || read_req || write_req;
            video <= !req;
            line <= req ? req_line : select_read ? read_line : write_line;
            be <= req ? req_be : {16{!select_read}};
            data <= req ? req_data : write_data;
            if (!req) slot <= slot + 1'b1;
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
