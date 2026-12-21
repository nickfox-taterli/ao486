// 一边等 VGA 拼完一帧, 一边给 720p 逐行备好数据. 两个时钟各自跑, 只在消隐时换页.
module scanout (
    input wire clk, running, frame, active,
    input wire [23:0] rgb,
    output wire [127:0] stats,

    input wire ui_clk,
    output wire write_req,
    output wire [23:0] write_line,
    output wire [127:0] write_data,
    input wire write_accept,
    output wire read_req,
    output wire [23:0] read_line,
    input wire read_accept, read_valid,
    input wire [127:0] read_data,

    input wire pixel_clk,
    input wire [10:0] x,
    input wire [9:0] y,
    input wire force_bars,
    output reg bars = 1,
    output wire [23:0] pixel
);
    wire valid, marker;
    wire [16:0] offset;
    wire [95:0] pixels;
    vga_capture source (
        .clk(clk), .running(running), .frame(frame), .active(active),
        .rgb(rgb), .stats(stats[95:0]), .ui_clk(ui_clk),
        .take(valid && (marker || write_accept)), .valid(valid),
        .marker(marker), .offset(offset), .pixels(pixels)
    );

    // 最高的 8 MiB 分四页. 正在显示和即将显示的两页都不碰, 新旧两帧同拍交换也没关系.
    reg [1:0] front = 0, ready = 1, back = 2;
    wire [1:0] a = back + 2'd1, b = back + 2'd2, c = back + 2'd3;
    reg [19:0] ready_size = 0, front_size = 0;
    assign write_req = valid && !marker;
    assign write_line = {5'b11111, back, offset};
    assign write_data = {32'd0, pixels};

    reg swap_req = 0, swap_ack = 0;
    (* ASYNC_REG = "TRUE" *) reg [1:0] swap_in = 0, swap_out = 0;
    always @(posedge ui_clk) begin
        if (valid && marker) begin
            ready <= back;
            ready_size <= pixels[19:0];
            back <= a != front && a != ready ? a : b != front && b != ready ? b : c;
        end
        swap_in <= {swap_in[0], swap_req};
        if (swap_in[1] != swap_ack) begin
            front <= ready;
            front_size <= ready_size;
            swap_ack <= swap_in[1];
        end
    end

    // 双行缓存. 读一行时, 另一行才交给 HDMI. 最后一包数据落地之后才确认.
    reg line_req = 0, line_ack = 0;
    reg [9:0] line_id = 0;
    (* ASYNC_REG = "TRUE" *) reg [1:0] line_in = 0, line_out = 0;
    reg [9:0] fetching;
    reg [7:0] sent = 0, received = 0, length = 0;
    (* ram_style = "block" *) reg [95:0] rows [0:511];
    assign read_req = sent < length;
    assign read_line = {5'b11111, front, fetching[8:0], sent};
    always @(posedge ui_clk) begin
        line_in <= {line_in[0], line_req};
        if (line_in[1] != line_ack && length == 0) begin
            length <= front_size[9:2];
            fetching <= line_id;
            sent <= 0;
            received <= 0;
        end
        if (read_req && read_accept)
            sent <= sent + 1'b1;
        if (read_valid) begin
            rows[{fetching[9], received}] <= read_data[95:0];
            received <= received + 1'b1;
            if (received + 1'b1 == length) begin
                line_ack <= line_in[1];
                length <= 0;
            end
        end
    end

    reg [9:0] width = 0, height = 0;
    reg [9:0] sx = 0, ex = 0, ey = 0;
    reg [8:0] sy = 0;
    wire [10:0] step_y = {1'b0, ey} + {1'b0, height};
    wire [10:0] step_x = {1'b0, ex} + {1'b0, width};
    wire [8:0] next_y = sy + {8'd0, step_y >= 720};
    // 按源行的奇偶轮换缓存. 放大时重复显示同一行, 只从 DDR 读一次.
    wire first = y == 747;
    wire prefetch = first || y == 0 || (y < 720 && step_y >= 720);
    wire [9:0] wanted = first ? 10'd0 : y == 0 ? 10'd1 : {1'b0, next_y} + 1'b1;
    reg queued = 0, completed = 0, row_ready = 0;
    reg [8:0] queued_y = 0;
    reg [9:0] even_row = 0, odd_row = 0;
    wire row_match = (sy[0] ? odd_row : even_row) == {1'b1, sy};
    reg swapped = 0;
    reg [15:0] underruns = 0, scans = 0;
    reg [31:0] counters = 0;
    (* ASYNC_REG = "TRUE" *) reg [1:0] bars_in = 3;

    // 用余数累加做最近邻缩放, 保留 4:3. 行缓存同步读, 提前一个点给地址.
    reg [95:0] group_rgb;
    reg [1:0] lane;
    wire [23:0] color = lane == 0 ? group_rgb[23:0]  : lane == 1 ? group_rgb[47:24] :
                        lane == 2 ? group_rgb[71:48] : group_rgb[95:72];
    assign pixel = x >= 160 && x < 1120 && row_ready ? color : 24'd0;
    always @(posedge pixel_clk) begin
        group_rgb <= rows[{sy[0], sx[9:2]}];
        lane <= sx[1:0];
        swap_out <= {swap_out[0], swap_ack};
        line_out <= {line_out[0], line_ack};
        bars_in <= {bars_in[0], force_bars};
        if (x == 0 && y == 720) begin
            swap_req <= !swap_req;
            bars <= bars_in[1];
            scans <= scans + 1'b1;
            counters <= {underruns, scans};
            even_row <= 0;
            odd_row <= 0;
            queued <= 0;
        end else if (completed != line_out[1]) begin
            completed <= line_out[1];
            if (line_id[9]) odd_row <= {1'b1, line_id[8:0]};
            else even_row <= {1'b1, line_id[8:0]};
        end
        if (swap_out[1] != swapped) begin
            swapped <= swap_out[1];
            {height, width} <= front_size;
        end
        if (queued && line_req == line_out[1]) begin
            line_req <= !line_req;
            line_id <= {queued_y[0], queued_y};
            queued <= 0;
        end
        if (x == 0 && !bars && prefetch && wanted < height) begin
            queued <= 1;
            queued_y <= wanted[8:0];
        end
        if (x == 0 && y < 720) begin
            sy <= y == 0 ? 9'd0 : next_y;
            ey <= y == 0 ? 10'd0 : step_y >= 720 ? step_y[9:0] - 10'd720 : step_y[9:0];
        end
        // 到真正要读第一个像素时再检查行号. 数据还没齐就整行留黑, 不拼上一帧的旧行.
        if (x == 158) begin
            row_ready <= y < 720 && width != 0 && row_match;
            if (y < 720 && !bars && width != 0 && !row_match)
                underruns <= underruns + 1'b1;
        end
        if (x < 159) begin
            sx <= 0;
            ex <= 0;
        end else if (x < 1119) begin
            if (step_x >= 960) sx <= sx + 1'b1;
            ex <= step_x >= 960 ? step_x[9:0] - 10'd960 : step_x[9:0];
        end
    end

    // 只给调试口送每帧一次的快照.
    (* ASYNC_REG = "TRUE" *) reg [2:0] snapshot = 0;
    reg [31:0] report = 0;
    always @(posedge clk) begin
        snapshot <= {snapshot[1:0], swap_req};
        if (snapshot[2] != snapshot[1]) report <= counters;
    end
    assign stats[127:96] = report;
endmodule
