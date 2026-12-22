`timescale 1ns/1ps
module disk_engine_tb #(parameter LINE_BITS = 24);
    reg clk = 0, rst_n = 0;
    always #5 clk = !clk;
    reg remote_disk = 0, host_ack = 0;
    wire [127:0] status;
    reg hd_lock = 0, fd_lock = 0;
    wire hd_wait, fd_wait, hd_grant, fd_grant;
    reg hd_wr = 0, fd_wr = 0;
    reg [1:0] hd_reg, fd_reg;
    reg [31:0] hd_param, fd_param;
    wire hd_rd_fifo, fd_rd_fifo, hd_wr_fifo, fd_wr_fifo;
    wire [31:0] to_fifo;
    reg [31:0] from_hd;
    reg [7:0] from_fd;
    wire valid;
    wire [LINE_BITS-1:0] line;
    wire [15:0] be;
    wire [127:0] wdata, rdata;
    reg done = 0;
    reg [127:0] mem[0:511];
    assign rdata = mem[line[8:0]];
    disk_engine #(.LINE_BITS(LINE_BITS)) dut(.*);

    integer pos, replies, j;
    reg [LINE_BITS-1:0] start;
    // 不同地址高位, 每组都跑到最后一行, 防止 16 扇区的长度回卷.
    always @(posedge clk) begin
        done <= valid && !done && $urandom_range(0, 2) == 0;
        if (done) begin
            if (line !== start + replies) $fatal(1, "行地址不对, %h", line);
            replies <= replies + 1;
            if (be == 'hffff) mem[line[8:0]] <= wdata;
        end
        if (hd_rd_fifo || fd_rd_fifo || hd_wr_fifo || fd_wr_fifo) pos <= pos + 1;
        if (hd_rd_fifo) from_hd <= 32'h56781234 + pos;
        if (fd_rd_fifo) from_fd <= pos[7:0] ^ 8'h96;
        if (hd_wr_fifo && to_fifo !== 32'h56781234 + pos) $fatal(1, "硬盘顺序不对, %d", pos);
        if (fd_wr_fifo && to_fifo[7:0] !== (pos[7:0] ^ 8'h96)) $fatal(1, "软盘顺序不对, %d", pos);
    end

    task transfer(input hd, input write_disk, input streamed);
        reg [31:0] lba;
        integer sectors;
        begin
            // 宽地址版在 1 GiB 边界前 8 个扇区开始, 检查高位正确进位.
            lba = hd ? (LINE_BITS == 28 ? 'h1ffff8 : 'h20000) : 'h7b000;
            start = streamed ? 'hf7e000 : lba << 5;
            sectors = hd ? 16 : 1;
            @(negedge clk);
            pos = 0;
            replies = 0;
            remote_disk = streamed;
            hd_lock = hd;
            fd_lock = !hd;
            @(negedge clk);
            if (!(hd ? hd_grant : fd_grant)) $fatal(1, "互斥请求没有响应");
            hd_lock = 0;
            fd_lock = 0;
            for (j = 0; j < 4; j = j + 1) begin
                @(negedge clk);
                hd_wr = hd;
                fd_wr = !hd;
                hd_reg = j;
                fd_reg = j;
                hd_param = j == 1 ? lba : j == 2 ? sectors : 2 + write_disk;
                fd_param = hd_param;
            end
            @(negedge clk);
            hd_wr = 0;
            fd_wr = 0;
            if (streamed) begin
                while (!status[0]) @(negedge clk);
                if (status[63:32] !== lba || status[6] !== write_disk || status[12:8] !== sectors)
                    $fatal(1, "主机请求参数不对");
                repeat (100) @(negedge clk);
                host_ack = 1;
                @(negedge clk);
                host_ack = 0;
            end
            while (hd_wait || fd_wait) @(negedge clk);
            if (pos != (hd ? 128*sectors : 512) || replies != sectors*32)
                $fatal(1, "传输长度不对");
        end
    endtask
    initial begin
        #22 rst_n = 1;
        transfer(0, 1, 0);
        transfer(0, 0, 0);
        transfer(1, 1, 0);
        transfer(1, 0, 0);
        transfer(1, 1, 1);
        transfer(1, 0, 1);
        $display("Disk engine OK");
        $finish;
    end
    initial #1000000 $fatal(1, "磁盘后端超时");
endmodule
