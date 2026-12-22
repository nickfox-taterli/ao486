`timescale 1ns/1ps
module vbe_watch_tb;
    bit clk,run,clear;
    always #5 clk=~clk;
    reg [62:0] req=0;
    reg [34:0] rsp=0;
    wire dirty;
    vbe_watch dut(.*);
    task automatic step(input bit want);
        @(negedge clk);
        if(dirty!==want) $fatal(1,"显存更新标记错误, t=%0t",$time);
    endtask
    task automatic store(input [26:0] a,input bit hit);
        req={2'b01,a[26:2],32'h12345678,4'b0011};
        step(0);req=0;
        repeat(3)step(0);
        // 这一拍恰好在清标记, 刚完成的写入不能丢.
        clear=1;rsp=2<<32;step(hit);
        clear=0;rsp=0;step(hit);
        clear=1;step(0);clear=0;
    endtask
    initial begin
        step(0);run=1;
        store(27'h3fffffc,0);
        store(27'h4000000,1);
        store(27'h47ffffc,1);
        store(27'h4800000,0);
        req={2'b10,25'h1000000,36'b0};step(0);req=0;
        rsp=3<<32;step(0);rsp=0;
        req={2'b01,25'h1000000,36'b0};step(0);req=0;
        rsp=6<<32;step(0);rsp=0;
        req={2'b01,25'h1000000,36'b0};step(0);req=0;
        run=0;step(0);run=1;rsp=2<<32;step(0);
        $display("HP0 显存边界, 清除竞争和写应答通过");
        $finish;
    end
endmodule
