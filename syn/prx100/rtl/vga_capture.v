// 只收可见像素, 不猜 VGA 同步极性和消隐长度. 一页有 512 行, 每行预留 1024 点.
module vga_capture (
    input wire clk, running, frame, active,
    input wire [23:0] rgb,
    output wire [95:0] stats,

    input wire ui_clk, take,
    output wire valid, marker,
    output wire [16:0] offset,
    output wire [95:0] pixels
);
    reg [10:0] x = 0, height = 0;
    reg [9:0] width = 0, saved_width = 0, saved_height = 0;
    reg [71:0] group_rgb;
    reg synced = 0, bad = 0;
    reg [31:0] captured = 0;
    reg [15:0] discarded = 0, overflows = 0;
    assign stats = {overflows, discarded, captured, 6'b0, saved_height, 6'b0, saved_width};

    // 帧尾包排在最后一笔写后面. 只有整帧的行宽一致, 没有丢包, 才允许换页.
    wire full;
    wire good = !bad && x == 0 && width >= 320 && height >= 200 && height <= 512;
    wire push = running && synced &&
                (frame ? good : (active && x[1:0] == 3 && x < 960 && height < 512));
    wire [113:0] packet = frame ? {1'b1, 93'b0, height[9:0], width} :
                          {1'b0, height[8:0], x[9:2], rgb, group_rgb};
    pixel_queue queue (
        .clk(clk), .push(push), .data(packet), .full(full),
        .ui_clk(ui_clk), .take(take), .valid(valid), .q({marker, offset, pixels})
    );

    always @(posedge clk) begin
        if (!running) begin
            synced <= 0;
            captured <= 0;
            discarded <= 0;
            overflows <= 0;
            saved_width <= 0;
            saved_height <= 0;
        end else if (frame) begin
            if (synced) begin
                if (good && !full) begin
                    captured <= captured + 1'b1;
                    saved_height <= height[9:0];
                    saved_width <= width;
                end else
                    discarded <= discarded + 1'b1;
            end
            x <= 0;
            height <= 0;
            width <= 0;
            bad <= 0;
            synced <= 1;
        end else if (active) begin
            group_rgb <= {rgb, group_rgb[71:24]};
            if (x < 960) x <= x + 1'b1;
            else bad <= 1;
        end else if (x != 0) begin
            if ((height != 0 && width != x[9:0]) || x[1:0] != 0)
                bad <= 1;
            width <= x[9:0];
            if (height < 512) height <= height + 1'b1;
            else bad <= 1;
            x <= 0;
        end
        if (push && full) begin
            overflows <= overflows + 1'b1;
            if (!frame) bad <= 1;
        end
    end
endmodule
