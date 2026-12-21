`timescale 1ns/1ps
module capture_tb;
    reg clk = 0, running = 0, frame = 0, active = 0, ui_clk = 0;
    always #8 clk = !clk;
    always #5 ui_clk = !ui_clk;
    reg [23:0] rgb;
    wire [95:0] stats, pixels;
    wire [16:0] offset;
    wire valid, marker;
    reg blocked = 0;
    wire take = !blocked && valid;
    vga_capture dut (.*);

    integer markers = 0, groups = 0;
    always @(posedge ui_clk) if (take) begin
        if (marker) begin
            if (pixels != {76'd0, 10'd200, 10'd320}) $fatal(1, "帧尾的尺寸不对");
            if (markers == 0 && groups != 16000) $fatal(1, "像素包数不对");
            markers = markers + 1;
        end else begin
            if (pixels[23:0] !== {5'd0, offset, 2'd0} ||
                pixels[95:72] !== {5'd0, offset, 2'd3}) $fatal(1, "像素串行顺序错了");
            groups = groups + 1;
        end
    end

    integer x, y;
    task send;
        input bad_width;
        begin
            for (y = 0; y < 200; y = y + 1) begin
                for (x = 0; x < (y == 54 && bad_width ? 316 : 320); x = x + 1) begin
                    active = 1;
                    rgb = (y << 10) + x;
                    @(negedge clk);
                end
                active = 0;
                repeat (4) @(negedge clk);
            end
            frame = 1;
            @(negedge clk);
            frame = 0;
            repeat (200) @(negedge clk);
        end
    endtask

    initial begin
        @(negedge clk);
        running = 1;
        frame = 1;
        @(negedge clk);
        frame = 0;
        // 先模拟一个能恢复的长停顿, 再测一直不接收时的整帧丢弃.
        blocked = 1;
        fork
            send(0);
            begin
                repeat (1850) @(negedge clk);
                blocked = 0;
            end
        join
        if (markers != 1 || stats[95:64] != 0) $fatal(1, "暂存不下 1800 个像素");
        send(1);
        blocked = 1;
        send(0);
        blocked = 0;
        repeat (200) @(negedge clk);
        send(0);
        if (markers != 2 || stats[63:32] != 2 || stats[79:64] != 2 || !stats[95:80])
            $fatal(1, "丢帧或恢复异常, %0d %h", markers, stats);
        $display("VGA 采集, 跨时钟, 错行和堵塞恢复 OK");
        $finish;
    end
endmodule
