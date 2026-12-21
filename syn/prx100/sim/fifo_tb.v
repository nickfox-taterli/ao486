`timescale 1ns/1ps
module fifo_tb;
    reg clk = 0, rst_n = 0, sclr = 0;
    always #5 clk = !clk;
    reg rdreq = 0, wrreq = 0;
    reg [31:0] data;
    wire [31:0] q;
    wire empty, full;
    wire [10:0] usedw;
    simple_fifo #(.width(32), .widthu(11)) dut(.*);

    reg [31:0] model[0:2047];
    integer level = 0, head = 0, i;
    task exchange(input push, input pop, input clear);
        begin
            @(negedge clk);
            data = $random;
            wrreq = push;
            rdreq = pop;
            sclr = clear;
            @(posedge clk);
            if (clear) begin
                head = 0;
                level = 0;
            end else begin
                if (pop && level > 0) begin
                    head = (head + 1) % 2048;
                    level = level - 1;
                end
                if (push && level < 2048) begin
                    model[(head + level) % 2048] = data;
                    level = level + 1;
                end
            end
            #1;
            if (empty !== (level == 0) || full !== (level == 2048) || usedw !== level[10:0])
                $fatal(1, "深度不对, 应有 %0d 项", level);
            if (level && model[head] !== q)
                $fatal(1, "队首数据不对, 应为 %h, 得到 %h", model[head], q);
        end
    endtask
    initial begin
        #16 rst_n = 1;
        repeat (32) exchange(1, 1, 0);
        repeat (2100) exchange(1, 0, 0);
        repeat (2100) exchange(1, 1, 0);
        repeat (2100) exchange(0, 1, 0);
        for (i = 0; i < 20000; i = i + 1)
            exchange($random, $random, i % 1500 == 0);
        $display("FIFO OK");
        $finish;
    end
endmodule
