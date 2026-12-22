// PS 照常处理第一个 IN, 在回包前把本扇区的 128 个双字写入 11 号寄存器.
// 只接中间连续的 IN, 最后一个双字交回 PS 去换扇区, 更新寄存器和触发中断.
module ide_read(
    input clk, input rst_n,
    input host_wr_en, input [3:0] host_wr_reg, input [31:0] host_wr_data,
    input request, input [3:0] size, input accept,
    output ready, output [31:0] data, output [8:0] position
);
    reg [7:0] loaded, cursor;
    reg active;
    wire fill = host_wr_en && host_wr_reg==11 && !active && !loaded[7];
    wire reset = host_wr_en && host_wr_reg==10;
    wire start = host_wr_en && host_wr_reg==5 && request;
    wire wide = size==4;
    (* ram_style="block" *) reg [31:0] sector [0:127];
    reg [31:0] q;
    always @(posedge clk) begin
        if(fill) sector[loaded[6:0]] <= host_wr_data;
        q <= sector[cursor[7:1]];
    end
    assign ready = active && request && cursor<254 && (size==2 || (wide && !cursor[0]));
    assign position = {cursor,1'b0};
    assign data = wide ? q : {16'd0,cursor[0] ? q[31:16] : q[15:0]};
    always @(posedge clk) begin
        if(!rst_n || reset) begin
            loaded <= 0;
            cursor <= 0;
            active <= 0;
        end else if(start) begin
            // 第一笔 PS 应答之前还不能抢答. 没装满或者宽度不对也留给 PS.
            loaded <= 0;
            active <= loaded[7] && (size==2 || wide);
            cursor <= wide ? 2 : 1;
        end else begin
            if(fill) loaded <= loaded + 1'b1;
            if(ready && accept) cursor <= cursor + (wide ? 8'd2 : 8'd1);
        end
    end
endmodule
