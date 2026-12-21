`timescale 1ns/1ps
module scanout_tb;
    reg clk = 0, pixel_clk = 0, ui_clk = 0;
    always #13 clk = !clk;
    always #7 pixel_clk = !pixel_clk;
    always #5 ui_clk = !ui_clk;

    reg running = 0, frame = 0, active = 0;
    reg [23:0] rgb;
    wire [127:0] stats;
    wire write_req, read_req, write_accept, read_accept, read_valid;
    wire [23:0] write_line, read_line, pixel;
    wire [127:0] write_data;
    reg [10:0] x = 0;
    reg [9:0] y = 721;
    wire force_bars = 0;
    wire bars;

    reg ready = 0;
    reg [15:0] random_bits = 16'hace1;
    reg req = 0;
    integer waited = 0;
    wire [23:0] req_line = 0;
    wire [15:0] req_be = 0;
    wire [127:0] req_data = 0;
    wire rd_valid, accepted;
    wire app_rdy = |random_bits[5:4], app_wdf_rdy = |random_bits[7:6];
    wire app_en, app_write;
    wire [23:0] line;
    wire [15:0] be;
    wire [127:0] data;
    reg [127:0] mem [0:524287], delay [0:18];
    reg [18:0] answers = 0;
    wire [127:0] read_data = delay[18];
    wire app_rd_data_valid = answers[18];
    scanout dut (.*);
    ddr_mux arbiter (.*);

    integer i, cpu_reads = 0, video_reads = 0;
    always @(posedge ui_clk) begin
        if (req && !accepted) begin
            waited <= waited + 1;
            if (waited > 64) $fatal(1, "PC 一直没拿到 DDR");
        end else begin
            req <= random_bits[3:0] == 0;
            waited <= 0;
        end
        if (read_req && read_accept) video_reads = video_reads + 1;
        ready <= 1;
        random_bits <= {random_bits[14:0], ^(random_bits & 16'hb400)};
        answers <= {answers[17:0], app_en && !app_write};
        if (app_en) begin
            if (app_write) begin
                if (line[23:19] != 31 || be != 16'hffff) $fatal(1, "帧缓存写越界");
                mem[line[18:0]] <= data;
            end else
                delay[0] <= line == 0 ? 128'habcdef01 : mem[line[18:0]];
        end
        for (i = 1; i <= 18; i = i + 1) delay[i] <= delay[i - 1];
        if (rd_valid) begin
            if (read_data !== 128'habcdef01) $fatal(1, "CPU 收到了显存数据");
            cpu_reads = cpu_reads + 1;
        end
    end

    integer col, row, n;
    initial begin
        @(negedge clk);
        running = 1;
        for (n = 1; n <= 6; n = n + 1) begin
            frame = 1;
            @(negedge clk);
            frame = 0;
            for (row = 0; row < 400; row = row + 1) begin
                for (col = 0; col < 720; col = col + 1) begin
                    active = 1;
                    rgb = {n[4:0], row[8:0], col[9:0]};
                    @(negedge clk);
                end
                active = 0;
                repeat (80) @(negedge clk);
            end
            repeat (8000) @(negedge clk);
        end
    end

    integer px, py, count = 0;
    reg [23:0] expected;
    initial begin
        wait (stats[63:32] == 1);
        repeat (100) @(posedge ui_clk);
        @(negedge pixel_clk);
        for (py = -30; py < 720; py = py + 1) begin
            y = py < 0 ? py + 750 : py;
            for (px = 0; px < 1650; px = px + 1) begin
                x = px;
                @(posedge pixel_clk);
                if (py >= 0 && px < 1280) begin
                    expected = px >= 160 && px < 1120 ?
                        (1 << 19) + (py * 400 / 720 << 10) + (px - 160) * 720 / 960 : 0;
                    if (bars || pixel !== expected)
                        $fatal(1, "坐标 %0d,%0d, 应有 %h, 实际 %h", px, py, expected, pixel);
                    count = count + 1;
                end
                @(negedge pixel_clk);
            end
        end
        if (dut.underruns || stats[95:64] || cpu_reads < 10000 || stats[63:32] < 3)
            $fatal(1, "有丢帧或漏读, %h", stats);
        if (video_reads != 400*180) $fatal(1, "源行重复读取或漏读, 读了 %0d 次", video_reads);
        $display("720p 像素校验 %0d, 并发 PC 读 %0d, 显示读 %0d, VGA 帧数 %0d OK",
                 count, cpu_reads, video_reads, stats[63:32]);
        $finish;
    end
    initial #50000000 $fatal(1, "换帧超时");
endmodule
