// 把一行起点的实部和虚部写在同一个字里, 小数各占 12 位.
// 四路分别算第 0, 1, 2, 3 列, 接着各走四列. 这样画面中间难算的点会分给四路.
module escape_row(
    input clk, input reset,
    input wr_en, input [3:0] wr_reg, input [31:0] wr_data,
    output busy, output [31:0] result
);
    reg [15:0] stride, imag;
    reg [1:0] select;
    wire start = !busy && wr_en && wr_reg==1;
    wire take = !busy && wr_en && wr_reg==2 && wr_data[9:0]<640;
    wire [3:0] active;
    wire [31:0] point [0:3];
    assign busy = |active;
    assign result = point[select];

    always @(posedge clk) begin
        if(reset) stride <= 16'd22;
        else if(!busy && wr_en && wr_reg==3) stride <= wr_data[15:0];
        if(start) imag <= wr_data[31:16];
        if(take) select <= wr_data[1:0];
    end

    genvar i;
    generate for(i=0;i<4;i=i+1) begin: lane
        // 起点按 16 位回绕. 最后一次更新每项最多再偏 4, 多留一位就能收下.
        reg run;
        reg [15:0] base;
        reg signed [16:0] x,y;
        wire signed [33:0] xx=x*x,yy=y*y,xy=x*y;
        reg [7:0] column;
        reg [9:0] steps;
        wire [33:0] radius = xx+yy;
        wire signed [33:0] difference = xx-yy;
        // 每列从第 0 步就记一对坐标, 之后每 32 步换一次. 连低位也相同才算走回上次记下的点.
        // 这个循环里没越界, 沿着同一条路再走也一样. 仍按跑满 768 步回给 486.
        reg [33:0] saved;
        always @(posedge clk) if(run && steps[4:0]==0) saved <= {x,y};
        wire closed = steps!=0 && saved=={x,y};
        wire bounded = closed || steps==768;
        wire finish = bounded || radius>34'd67108864;
        wire [11:0] level = bounded ? 0 : |radius[33:30] ? 12'hfff : radius[29:18];
        wire [9:0] count = closed ? 10'd768 : steps;
        assign active[i] = run;
        always @(posedge clk) begin
            if(reset) run <= 0;
            else if(start) begin
                base <= wr_data[15:0]+stride*i[1:0];
                run <= 1;
                steps <= 0;
                column <= 0;
                x <= 0;
                y <= 0;
            end else if(run) begin
                if(finish) begin
                    x <= 0;
                    y <= 0;
                    steps <= 0;
                    base <= base+{stride[13:0],2'b0};
                    column <= column+1'b1;
                    if(column==159) run <= 0;
                end else begin
                    // 三个乘积在同一拍里算. 先看本轮的半径, 刚越界的那一步不会多算.
                    x <= difference[28:12]+{base[15],base};
                    y <= xy[27:11]+{imag[15],imag};
                    steps <= steps+1'b1;
                end
            end
        end

        // 每路写各自的半块 BRAM, 把真实列号跟结果放在一起. 等最慢的一路也写完才允许读.
        (* ram_style="block" *) reg [31:0] row [0:159];
        reg [31:0] data;
        always @(posedge clk) begin
            if(run && finish) row[column] <= {column,i[1:0],count,level};
            if(take) data <= row[wr_data[9:2]];
        end
        assign point[i] = data;
    end endgenerate
endmodule
