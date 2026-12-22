`timescale 1ns/1ps
module vbe_watch_tb;
    bit clk,run,clear;
    always #5 clk=~clk;
    reg [62:0] req=0;
    reg [34:0] rsp=0;
    wire dirty, saved;
    wire [5:0] first, last;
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
        if(saved!==hit || (hit && (first!==a[22:17] || last!==first)))
            $fatal(1,"清完标记后取回的显存范围不对");
    endtask
    task automatic update(input bit [5:0] region, input bit take);
        req={2'b01,4'h8,region,15'd0,36'd0};@(negedge clk);req=0;
        clear=take; rsp=2<<32;step(1);
        clear=0; rsp=0;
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
        update(32,0);update(4,0);update(48,0);update(24,0);
        update(1,1);
        if(!saved || first!=4 || last!=48) $fatal(1,"多处改动的范围没收全");
        update(9,0);
        if(first!=4 || last!=48) $fatal(1,"锁存后的范围又变了");
        clear=1;step(0);
        if(!saved || first!=1 || last!=9) $fatal(1,"清标记那拍的写入丢了");
        step(0);clear=0;
        if(saved) $fatal(1,"空帧里不应有内容");
        $display("HP0 显存范围, 清除竞争和写应答通过");
        $finish;
    end
endmodule
