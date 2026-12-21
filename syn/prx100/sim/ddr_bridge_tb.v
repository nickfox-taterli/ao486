`timescale 1ns/1ps
module ddr_bridge_tb;
    reg clk = 0, ui_clk = 0, calibrated = 0;
    always #15 clk = !clk;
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
        if (req && accepted) begin
            if (!calibrated || !valid || req_line !== line || req_be !== be ||
                req_data !== wdata || delay > 0)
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
        #2000000 $fatal(1, "超时");
    end
    initial begin
        for (i = 0; i < 2000; i = i + 1) begin
            @(negedge clk);
            valid = 1;
            be = i[0] ? $random : 0;
            line = $random;
            wdata = {$random, $random, $random, $random};
            @(posedge clk);
            while (!done) @(posedge clk);
            if (count != i + 1 || (be == 0 && rdata !== ~wdata))
                $fatal(1, "返回值或请求次数不对, i=%0d", i);
        end
        $display("DDR bridge OK");
        $finish;
    end
endmodule
