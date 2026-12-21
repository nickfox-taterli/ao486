// 每位共用相同的读写地址和使能. 比较任一数据位就能覆盖 136 位队列的每一位.
// 两个实例都从复位开始, 之后不限制读写, 清空, 复位或数据的顺序.
module fifo_equiv(input clk, reset, sclr, rdreq, wrreq, data);
    reg started = 0;
    always @(posedge clk) started <= 1;
    wire rst_n = started && !reset;
    wire empty_a, full_a, q_a, empty_b, full_b, q_b;
    wire [3:0] used_a, used_b;
    simple_fifo #(.width(1), .widthu(4)) a (
        clk, rst_n, sclr, rdreq, wrreq, data, empty_a, full_a, q_a, used_a
    );
    simple_fifo #(.width(1), .widthu(4), .spare(1'b1)) b (
        clk, rst_n, sclr, rdreq, wrreq, data, empty_b, full_b, q_b, used_b
    );

    // 展开两个实例后由 fifo_equiv.tcl 接到实际寄存器. 这些关系也要证明, 不作假设.
    wire [3:0] ar, aw;
    wire [4:0] br, bw;
    wire [15:0] ma;
    wire [31:0] mb;
    wire [4:0] level = {full_b,used_b};
    always @* if (rst_n) begin
        assert({empty_a, full_a, used_a} == {empty_b, full_b, used_b});
        assert(level <= 16);
        assert(br[3:0] == ar && bw[3:0] == aw);
        assert(br+level == bw);
        // 空的时候没有有效队首, 底下的 RAM 可以留下不同内容.
        if (!empty_a) assert(q_a == q_b);
    end
    genvar i;
    generate for (i=0; i<32; i=i+1) begin: slots
        wire [4:0] distance = i[4:0]-br;
        always @* if (rst_n && distance < level)
            assert(mb[i] == ma[i%16]);
    end endgenerate
endmodule
