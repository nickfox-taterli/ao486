`timescale 1ns/1ps
module fifo_tb #(parameter BITS=11, WIDTH=32, SPARE=0);
    localparam DEPTH=2**BITS;
    reg clk = 0, rst_n = 0, sclr = 0;
    always #5 clk = !clk;
    reg rdreq = 0, wrreq = 0;
    reg [WIDTH-1:0] data;
    wire [WIDTH-1:0] q;
    wire empty, full;
    wire [BITS-1:0] usedw;
    simple_fifo #(.width(WIDTH), .widthu(BITS), .spare(SPARE)) dut(.*);

    reg [WIDTH-1:0] model[0:DEPTH-1];
    integer level = 0, head = 0, i;
    task exchange(input push, input pop, input clear);
        begin
            @(negedge clk);
            data = {$random,$random,$random,$random,$random};
            wrreq = push;
            rdreq = pop;
            sclr = clear;
            @(posedge clk);
            if (clear) begin
                head = 0;
                level = 0;
            end else begin
                if (pop && level > 0) begin
                    head = (head + 1) % DEPTH;
                    level = level - 1;
                end
                if (push && level < DEPTH) begin
                    model[(head + level) % DEPTH] = data;
                    level = level + 1;
                end
            end
            #1;
            if (empty !== (level == 0) || full !== (level == DEPTH) || usedw !== level[BITS-1:0])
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
        $display("FIFO 通过, 宽度 %0d, 容量 %0d, 额外地址位 %0d",WIDTH,DEPTH,SPARE);
        $finish;
    end
endmodule
