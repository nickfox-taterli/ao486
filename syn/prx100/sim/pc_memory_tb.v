`timescale 1ns/1ps
module pc_memory_tb;
    reg clk = 0, rst_n = 0, a20 = 1;
    always #5 clk = !clk;
    wire [7:0] ram_mib = 32;
    reg [31:0] av_addr, av_wdata;
    reg [3:0] av_be;
    reg [2:0] av_burst;
    reg av_read = 0, av_write = 0;
    wire av_wait, av_rvalid;
    wire [31:0] av_rdata;
    wire valid, vga_read, vga_write;
    wire [23:0] line;
    wire [15:0] be;
    wire [127:0] wdata;
    wire [16:0] vga_addr;
    wire [7:0] vga_wdata;
    reg [7:0] vga_rdata;
    reg done = 0;
    reg [127:0] rdata;
    reg other_write = 0;
    reg [23:0] other_line = 0;
    wire [127:0] cache_stats;
    pc_memory dut(.*);

    reg [7:0] ram[0:1048575], vram[0:131071], model[0:1048575];
    integer i, j, lines = 0;
    always @(posedge clk) begin
        if (vga_write) vram[vga_addr] <= vga_wdata;
        if (vga_read) vga_rdata <= vram[vga_addr];
        if (valid && (!a20 && line[16] || |line[23:16] || line[15:13] == 5))
            $fatal(1, "发到 DDR 的地址不对, line=%h", line);
        done <= valid && !done && $urandom_range(0, 3) == 0;
        if (valid && done) begin
            lines <= lines + 1;
            for (i = 0; i < 16; i = i + 1)
                if (be[i]) ram[line*16+i] <= wdata[i*8 +: 8];
        end
        // 连续两次读同一行时, 检查缓存写入没有偷用应答结束后的数据.
        if (valid && !done)
            for (i = 0; i < 16; i = i + 1)
                rdata[i*8 +: 8] <= ram[line*16+i];
        else
            rdata <= 'x;
    end

    task access(input [31:0] base, input [2:0] n, input wr);
        integer beat, b, addr;
        begin
            @(negedge clk);
            av_addr = base;
            av_burst = n;
            av_be = 15;
            av_read = !wr;
            av_write = wr;
            for (beat = 0; beat < n; beat = beat + 1) begin
                addr = (base + beat*4) & 'hfffff;
                if (wr) begin
                    av_be = $urandom_range(1,15);
                    av_wdata = $random;
                    @(posedge clk);
                    while (av_wait) @(posedge clk);
                    for (b = 0; b < 4; b = b + 1)
                        if (av_be[b]) model[addr+b] = av_wdata[b*8 +: 8];
                    @(negedge clk);
                end else begin
                    if (beat == 0) begin
                        @(posedge clk);
                        while (av_wait) @(posedge clk);
                        @(negedge clk);
                        av_read = 0;
                    end
                    @(posedge clk);
                    while (!av_rvalid) @(posedge clk);
                    for (b = 0; b < 4; b = b + 1)
                        if (av_rdata[b*8 +: 8] !== model[addr+b])
                            $fatal(1, "第 %d 拍读错, %h 读到 %h, 应为 %h", beat, addr+b,
                                   av_rdata[b*8 +: 8], model[addr+b]);
                end
            end
            av_write = 0;
        end
    endtask

    integer k;
    reg [31:0] start;
    initial begin
        for (j = 0; j < 1048576; j = j + 1) begin
            ram[j] = j[7:0];
            model[j] = j[7:0];
            if (j < 131072) vram[j] = j[7:0];
        end
        #22 rst_n = 1;
        access('hfffffff0, 4, 0);
        if (lines != 1) $fatal(1, "一行取指发了多次请求");
        if (dut.lanes[0].bytes[255] !== model['hffff0]) $fatal(1, "缓存行没写进去");
        access('hffff0, 4, 0);
        if (lines != 1 || cache_stats[31:0] != 1) $fatal(1, "BIOS 别名没命中");
        access('hffff4, 1, 1);
        access('hfffffff0, 4, 0);
        if (lines != 2 || cache_stats[31:0] != 2) $fatal(1, "部分写没更新缓存");
        // 模拟 DMA 正好在 CPU 查缓存的那拍写入同一行.
        fork
            begin
                @(negedge clk);
                @(negedge clk);
                other_write = 1;
                other_line = 'hffff;
                ram['hffff3] = 'h37;
                model['hffff3] = 'h37;
                @(negedge clk);
                other_write = 0;
            end
            access('hffff0, 4, 0);
        join
        if (lines != 3 || cache_stats[127:96] != 1) $fatal(1, "DMA 写后没重新取数");
        access('hefff0, 4, 0);
        access('hffff0, 4, 0);
        if (lines != 5) $fatal(1, "缓存冲突时串行");
        @(negedge clk);
        rst_n = 0;
        @(negedge clk);
        rst_n = 1;
        access('hffff0, 4, 0);
        if (lines != 6 || cache_stats[63:32] != 1) $fatal(1, "复位后仍然有旧数据");
        a20 = 0;
        access('h100000, 4, 0);
        access('h1a0000, 4, 1);
        access('ha0000, 4, 0);
        access('h1bfff8, 4, 0);
        a20 = 1;
        for (k = 0; k < 500; k = k + 1) begin
            case (k % 4)
                0: start = 'h9fff4;
                1: start = 'hbfff8;
                2: start = 'hb8000 + 4 * $urandom_range(0, 80);
                3: start = 4 * $urandom_range(0, 16384);
            endcase
            access(start, $urandom_range(1,4), 1);
            access(start, 4, 0);
        end
        $display("Avalon memory OK. 命中 %d, 未命中 %d, 写 %d",
                 cache_stats[31:0], cache_stats[63:32], cache_stats[95:64]);
        $finish;
    end
    initial #2000000 $fatal(1, "超时");
endmodule
