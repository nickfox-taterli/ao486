`timescale 1ns/1ps
module ddr_bridge_tb #(parameter real HALF = 11.0, parameter integer JOBS = 6000);
    reg clk = 0, ui_clk = 0, calibrated = 0;
    always #(HALF) clk = !clk;
    always #5 ui_clk = !ui_clk;
    reg valid = 0;
    wire done, req;
    wire [23:0] req_line;
    wire [15:0] req_be;
    wire [127:0] req_data, rdata;
    reg [23:0] line;
    reg [15:0] be;
    reg [127:0] wdata;
    reg accepted = 0, rd_valid = 0;
    reg [127:0] rd_data;
    ddr_bridge dut(.*);

    integer delay = 0, count = 0;
    always @(posedge ui_clk) begin
        accepted <= $random;
        if (dut.want_read && dut.want_write)
            $fatal(1, "同一笔请求不应同时发出读和写");
        if (req && accepted) begin
            if (!calibrated || !valid || req_line !== line || req_be !== be ||
                req_data !== wdata || delay > 0 || dut.want_write !== (|be))
                $fatal(1, "跨时钟请求有错");
            count <= count + 1;
            if (req_be == 0)
                delay <= $urandom_range(1, 30);
        end
        rd_valid <= delay == 1;
        rd_data <= delay == 1 ? ~wdata : 128'bx;
        if (delay > 0)
            delay <= delay - 1;
    end

    integer i;
    initial begin
        #500 calibrated = 1;
        #6000000 $fatal(1, "超时");
    end
    initial begin
        for (i = 0; i < JOBS; i = i + 1) begin
            @(negedge clk);
            valid = 1;
            // 随机连续读, 连续写和读写切换, 两个请求位都要覆盖多次翻转.
            be = $urandom_range(0,1) ? $random : 0;
            line = $random;
            wdata = {$random, $random, $random, $random};
            @(posedge clk);
            while (!done) @(posedge clk);
            if (count != i + 1 || (be == 0 && rdata !== ~wdata))
                $fatal(1, "返回值或请求次数不对, i=%0d", i);
        end
        $display("DDR bridge OK, PC 周期 %0.3f ns, %0d 笔", 2*HALF, count);
        $finish;
    end
endmodule
