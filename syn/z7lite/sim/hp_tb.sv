`timescale 1ns/1ps
// 故意把三个握手错开. 留着写应答时改输入, 确认旧地址和数据还能保持.
module hp_tb;
    bit clk, rst_n;
    always #5 clk=~clk;
    reg [62:0] req=0;
    wire [34:0] rsp;
    wire busy,arvalid,awvalid,wvalid,rready,bready;
    wire [31:0] araddr,awaddr,wdata;
    wire [3:0] wstrb;
    bit arready,awready,wready,bvalid,rvalid,rlast;
    reg [31:0] rdata=0;
    reg [1:0] rresp=0,bresp=0;
    hp_master dut(.*);
    task automatic step;
        @(negedge clk);
    endtask
    task automatic check(input bit good);
        if(!good) $fatal(1,"HP0 时序不对, t=%0t",$time);
    endtask
    initial begin
        step(); rst_n=1;
        req={2'b01,25'h1ffffff,32'hdeadcafe,4'b0110};
        step(); req=0;
        repeat(3) begin
            check(awvalid && wvalid && busy && awaddr==32'h17fffffc);
            check(wdata==32'hdeadcafe && wstrb==6 && bready);
            step();
        end
        wready=1; step(); wready=0;
        check(!wvalid && awvalid && !rsp[33]);
        step(); awready=1; step(); awready=0;
        check(!awvalid && busy && !rsp[33]);
        bvalid=1; #1; check(rsp[34:32]==3'b010);
        step(); bvalid=0; check(!busy);
        req={2'b10,25'h1fffffd,36'b0};
        step(); req=0; step();
        check(arvalid && araddr==32'h17fffff0 && busy);
        arready=1; step(); arready=0;
        for(integer i=0;i<4;i++) begin
            check(!arvalid && rready);
            step(); rvalid=1; rlast=i==3; rdata=32'hc000+i; #1;
            check(rsp=={1'b0,rlast,1'b1,rdata});
            step(); rvalid=0;
        end
        check(!busy);
        req={2'b01,25'b0,36'h2345};
        step(); req=0; awready=1;
        step(); awready=0; check(!awvalid && wvalid && awaddr==32'h10000000);
        wready=1; step(); wready=0;
        bvalid=1; bresp=2; #1; check(rsp[34] && rsp[33]);
        step(); bvalid=0;
        req={2'b10,61'b0}; step(); req=0; arready=1; step();
        arready=0; rvalid=1; rlast=1; #1;
        check(rsp[34] && rsp[33]);
        step(); check(!busy);
        $display("HP0 PASS");
        $finish;
    end
endmodule
