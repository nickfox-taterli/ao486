// 在仿真里把读写通道故意错开, 让 GP0 经历板上程序不太容易碰到的反压.
module gp_tb;
    bit clk, rst_n;
    always #5 clk = !clk;
    bit arvalid, awvalid, wvalid, rready, bready, wlast;
    bit [3:0] arlen, awlen, wstrb;
    bit [11:0] arid, awid;
    bit [31:0] araddr, awaddr, wdata;
    wire arready, awready, wready, bvalid, rvalid, rlast;
    wire [11:0] rid, bid;
    wire [1:0] rresp,bresp;
    wire [31:0] rdata,wr_data;
    wire [3:0] rd_reg,wr_reg;
    wire wr_en;
    wire [31:0] rd_data=32'h11110000+rd_reg;
    gp_slave dut(.*);
    integer writes=0;
    always @(posedge clk) if(wr_en) begin
        writes <= writes + 1;
        if(wr_reg!=5 || wr_data!=32'hdeadbeef) $fatal(1,"写错地址或内容");
    end
    task step;
        @(negedge clk);
    endtask
    initial begin
        repeat(3) step();
        rst_n=1;
        arvalid=1; arid=12'h125; araddr=32'h43c10020;
        wvalid=1; wlast=1; wstrb=15; wdata=32'hdeadbeef;
        step();
        arvalid=0; araddr=0; arid=0;
        if(writes!=0) $fatal(1,"地址还没到就写了");
        awvalid=1; awid=12'h5ab; awaddr=32'h43c10014;
        step();
        awvalid=0; awaddr=0; awid=0;
        step();
        wvalid=0; wdata=0;
        repeat(7) begin
            if(!rvalid || !rlast || rresp || rid!=12'h125 || rdata!=32'h11110008) $fatal(1,"读响应没等好");
            if(!bvalid || bresp || bid!=12'h5ab || writes!=1) $fatal(1,"写响应没等好");
            step();
        end
        rready=1; bready=1;
        step();
        if(rvalid || bvalid) $fatal(1,"重复响应");
        // 这块窗口只收单个完整字, 遇到突发读仍然要返回足够的拍数.
        arvalid=1; arlen=2; araddr=32'h43c10000;
        awvalid=1; awaddr=32'h43c10000;
        step();
        arvalid=0; awvalid=0; wvalid=1; wstrb=3;
        if(!rvalid || rlast || rresp!=2) $fatal(1,"突发读首拍");
        step();
        wvalid=0;
        if(!bvalid || bresp!=2 || writes!=1) $fatal(1,"半字写不能生效");
        if(!rvalid || rlast || rresp!=2) $fatal(1,"突发读中间拍");
        step();
        if(!rvalid || !rlast || rresp!=2) $fatal(1,"突发读末拍");
        step();
        if(rvalid || writes!=1) $fatal(1,"突发访问结束时出错");
        $display("GP0 PASS");
        $finish;
    end
endmodule
