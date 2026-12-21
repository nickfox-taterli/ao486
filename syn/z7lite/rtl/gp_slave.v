// 这里走 GP0 的设备访问, 一次对齐读写一个 32 位字.
// 先收地址再收写数据, 返回通道堵住时保持 ID 和数据.
module gp_slave(
    input clk, input rst_n,
    input arvalid, output arready, input [11:0] arid, input [31:0] araddr, input [3:0] arlen,
    output reg rvalid, input rready, output reg [11:0] rid, output reg [31:0] rdata,
    output reg [1:0] rresp, output rlast,
    input awvalid, output awready, input [11:0] awid, input [31:0] awaddr, input [3:0] awlen,
    input wvalid, output reg wready, input [31:0] wdata, input [3:0] wstrb, input wlast,
    output reg bvalid, input bready, output reg [11:0] bid, output reg [1:0] bresp,

    output [3:0] rd_reg, input [31:0] rd_data,
    output wr_en, output reg [3:0] wr_reg, output [31:0] wr_data
);
    reg [3:0] left;
    assign arready = !rvalid;
    assign awready = !wready && !bvalid;
    assign rd_reg = araddr[5:2];
    assign wr_data = wdata;
    assign rlast = left == 0;
    assign wr_en = wready && wvalid && wlast && !bresp[1] && (&wstrb);

    // 出了窗口或用了突发访问时, 收完这笔, 顺便报错给 PS.
    always @(posedge clk) begin
        if(!rst_n) begin
            rvalid <= 0;
            wready <= 0;
            bvalid <= 0;
        end else begin
            if(arvalid && arready) begin
                rid <= arid;
                left <= arlen;
                rdata <= rd_data;
                rvalid <= 1;
                rresp <= {arlen != 0 || araddr[31:6] != (32'h43c10000 >> 6) || |araddr[1:0], 1'b0};
            end else if(rvalid && rready) begin
                if(rlast) rvalid <= 0;
                else left <= left - 1'b1;
            end

            if(awvalid && awready) begin
                bid <= awid;
                wr_reg <= awaddr[5:2];
                bresp <= {awlen != 0 || awaddr[31:6] != (32'h43c10000 >> 6) || |awaddr[1:0], 1'b0};
                wready <= 1;
            end
            if(wready && wvalid && wlast) begin
                if(!(&wstrb)) bresp <= 2'b10;
                bvalid <= 1;
                wready <= 0;
            end
            if(bvalid && bready) bvalid <= 0;
        end
    end
endmodule
