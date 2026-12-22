// 当 x86 改由 A9 执行时, GP0 上的四个统计寄存器暂时借给客机实验端口.
// 同一时刻只有一个处理器能用这组地址. PL 核启动或 PS 写 10 就清空旧状态.
module z7_io(
    input clk, input rst_n, input run,
    input wr_en, input [3:0] wr_reg, input [31:0] wr_data,
    output reg [31:0] answer, output reg [31:0] count, output reg ready
);
    always @(posedge clk) begin
        if(!rst_n || run || (wr_en && wr_reg==10)) begin
            answer <= 0;
            count <= 0;
            ready <= 0;
        end else if(wr_en) begin
            if(wr_reg==11) begin
                answer <= {wr_data[24:0],wr_data[31:25]}+32'h01048610;
                count <= count+1'b1;
            end
            if(wr_reg==13) ready <= wr_data[0];
        end
    end
endmodule
