// 把一行起点的实部和虚部写在同一个字里, 小数各占 12 位.
// 每点按 z = z*z + c 迭代. 刚跳出半径 2 时的模方也得带回, 颜色过渡才和软件一致.
module escape_row(
    input clk, input reset,
    input wr_en, input [3:0] wr_reg, input [31:0] wr_data,
    output reg busy, output reg [31:0] result
);
    reg signed [15:0] base, imag, stride;
    // 起点用 16 位, 最后一次更新每项最多再偏 4, 多留一位就能收下.
    reg signed [16:0] x,y;
    reg signed [33:0] xx,yy,xy;
    reg [9:0] column,steps;
    reg phase;
    wire [33:0] radius = xx+yy;
    wire signed [33:0] difference = xx-yy;
    wire finish = steps==768 || radius>34'd67108864;
    wire [11:0] level = steps==768 ? 0 : |radius[33:30] ? 12'hfff : radius[29:18];
    (* ram_style="block" *) reg [31:0] row [0:639];

    // 乘法和累加各用一拍. 三个乘积来自同一个点, 复用这一组乘法器算完整行.
    always @(posedge clk) begin
        xx <= x*x;
        yy <= y*y;
        xy <= x*y;
        if(reset) begin
            busy <= 0;
            stride <= 16'sd22;
        end else if(!busy) begin
            if(wr_en && wr_reg==3) stride <= wr_data[15:0];
            if(wr_en && wr_reg==1) begin
                base <= wr_data[15:0];
                imag <= wr_data[31:16];
                busy <= 1;
                phase <= 0;
                steps <= 0;
                column <= 0;
                x <= 0;
                y <= 0;
            end
        end else begin
            phase <= !phase;
            if(phase && finish) begin
                x <= 0;
                y <= 0;
                steps <= 0;
                base <= base+stride;
                column <= column+1'b1;
                if(column==639) busy <= 0;
            end else if(phase) begin
                x <= difference[28:12]+{base[15],base};
                y <= xy[27:11]+{imag[15],imag};
                steps <= steps+1'b1;
            end
        end
    end

    // 读的时候附上列号. ARM 逐字核对序号, 不能把上一次读取的结果算进来.
    always @(posedge clk) begin
        if(busy && phase && finish) row[column] <= {column,steps,level};
        if(!busy && wr_en && wr_reg==2 && wr_data[9:0]<640) result <= row[wr_data[9:0]];
    end
endmodule
