`timescale 1ns/1ps
`include "defines.v"
module fetch_tb;
    bit clk, rst_n, jump, take, load, send;
    bit [31:0] target, data;
    bit [3:0] regno;
    wire empty;
    wire [67:0] bytes;
    always #5 clk=~clk;
    split_memory dut(
        .clk(clk), .rst_n(rst_n), .read_do(load), .read_address(32'h3120), .read_length(4'd4),
        .read_cpl(2'd0), .read_rmw(1'b0), .read_lock(1'b0),
        .write_do(1'b0), .io_read_do(1'b0), .io_write_do(1'b0), .tlbcheck_do(1'b0),
        .invdcode_do(1'b0), .invddata_do(1'b0), .wbinvddata_do(1'b0),
        .tlbflushsingle_do(1'b0), .tlbflushall_do(1'b0),
        .prefetch_cpl(2'd0), .prefetch_eip(target), .cs_cache(64'h00000000000000ff),
        .cr0_pg(1'b0), .cr0_wp(1'b0), .cr0_am(1'b0), .cr0_cd(1'b0), .cr0_nw(1'b0),
        .acflag(1'b0), .cr3(32'd0), .prefetchfifo_accept_do(take),
        .prefetchfifo_accept_data(bytes), .prefetchfifo_accept_empty(empty),
        .pipeline_after_read_empty(1'b1), .pipeline_after_prefetch_empty(1'b1),
        .pr_reset(jump), .rd_reset(1'b0), .exe_reset(1'b0), .wr_reset(1'b0),
        .host_rd_reg(4'd0), .host_wr_reg(regno), .host_wr_data(data), .host_wr_en(send)
`ifdef AO486_HP
        // 故意连反, 不能因为猜错就发出一笔不存在的读或漏掉真请求.
        , .ddr_rsp(36'd0), .read_hint(!load)
`endif
    );
    task automatic step;
        @(negedge clk);
    endtask
    task automatic check(input bit good);
        if(!good) $fatal(1,"取指错了, t=%0t op=%0d pc=%x addr=%x n=%0d",$time,dut.op,dut.pc,dut.address,dut.size);
    endtask
    task automatic reply(input [3:0] port, input [31:0] value);
        repeat(8) begin
            if(dut.visible!=0) begin
                regno=port; data=value; send=1; step(); send=0;
                disable reply;
            end
            step();
        end
        $fatal(1,"PS 没等到请求");
    endtask
    initial begin
        step(); step();
        rst_n=1; jump=1; target=32'h20; step(); jump=0; step();
        check(dut.op==1 && dut.address=='h20 && dut.size==8);
        reply(6,32'h12345678);
        repeat(4) begin
            step(); check(!empty && bytes[67:32]=='h812345678 && dut.op==0);
        end
        // 本拍取完就启动, 遇到晚到的跳转要吞掉旧回包.
        take=1; step(); take=0;
        check(empty && dut.op==1 && dut.address=='h28);
        target='h54; jump=1; step(); jump=0;
        reply(6,32'hcafebabe);
        check(empty && dut.pc=='h54);
        step(); check(dut.op==1 && dut.address=='h54);
        reply(6,32'h11223344);
        // 接收和读数据同时到, 数据优先. 返回后从正确的下一条地址继续.
        load=1; take=1; step(); load=0; take=0;
        check(empty && dut.op==2 && dut.address=='h3120);
        reply(5,32'h89abcdef);
        check(dut.read_done && dut.read_data=='h89abcdef);
        step(); check(dut.op==1 && dut.address=='h5c);
        reply(6,32'h1234);
        take=1; jump=1; target='hfc; step(); jump=0; take=0;
        check(empty && dut.op==0);
        step(); check(dut.op==1 && dut.size==4 && dut.address=='hfc);
        reply(5,32'hbeef);
        check(!empty && bytes[67:64]==4);
        take=1; step(); take=0;
        check(dut.op==0 && empty);
        step(); check(!empty && bytes[67:64]==`PREFETCH_GP_FAULT && dut.op==0);
        // 模拟跨页时只回前 3 字节的情况. 再试一次重取和取指页错, 失败的两次都不能推进 PC.
        jump=1; target='h35; step(); jump=0; step();
        reply(1,32'hc0ffee); reply(2,32'd0); reply(3,32'd3);
        check(!empty && bytes=={4'd3,64'hc0ffee} && dut.pc=='h38);
        take=1; step(); take=0;
        reply(3,32'h40);
        check(empty && dut.pc=='h38); step();
        reply(3,32'h290);
        check(!empty && bytes[67:64]==`PREFETCH_PF_FAULT && dut.pc=='h38 &&
              dut.tlb_code_pf_cr2=='h38 && dut.tlb_code_pf_error_code==5);
        $display("Z7 FETCH PASS");
        $finish;
    end
endmodule
