`timescale 1ns/1ps
module ide_tb;
    bit clk,rst_n,read_io,drop,wr;
    bit [15:0] portnum=16'h1f0;
    bit [2:0] width;
    bit [3:0] regno, rdno;
    bit [31:0] value;
    wire [31:0] data, status;
    wire done;
    always #5 clk=~clk;
    split_memory dut(
        .clk(clk), .rst_n(rst_n), .pr_reset(1'b1), .rd_reset(drop), .exe_reset(1'b0), .wr_reset(1'b0),
        .write_do(1'b0), .io_write_do(1'b0), .tlbcheck_do(1'b0), .read_do(1'b0),
        .io_read_do(read_io), .io_read_address(portnum), .io_read_length(width),
        .io_read_done(done), .io_read_data(data), .pipeline_after_read_empty(1'b1),
        .invdcode_do(1'b0), .invddata_do(1'b0), .wbinvddata_do(1'b0),
        .tlbflushsingle_do(1'b0), .tlbflushall_do(1'b0),
        .host_rd_reg(rdno), .host_rd_data(status), .host_wr_reg(regno),
        .host_wr_data(value), .host_wr_en(wr), .ddr_rsp(36'd0), .read_hint(1'b0)
    );
    task automatic step;
        @(negedge clk);
    endtask
    task automatic verify(input bit ok);
        if(!ok) $fatal(1,"IDE 读错, t=%0t, port=%x n=%d, pos=%d, data=%x, status=%x",
                       $time,portnum,width,dut.ide_pos,data,status);
    endtask
    task automatic send(input bit [3:0] r, input bit [31:0] d);
        regno=r;value=d;wr=1;step();wr=0;
    endtask
    task automatic begin_in(input bit [2:0] n,input bit host);
        width=n;read_io=1;step();read_io=0;step();
        verify(status[18] && status[2:0]==(host ? 5 : 0) && !done);
    endtask
    function automatic [31:0] word_at(input integer i);
        word_at=32'hbad00000^(i*32'h01ff0113);
    endfunction
    task automatic start(input bit [2:0] n,input integer count);
        begin_in(n,1);
        send(10,0);
        for(integer i=0;i<count;i++) begin
            send(11,word_at(i));
            verify(status[2:0]==5 && !done);
        end
        send(5,word_at(0));
        verify(done && data==word_at(0));
    endtask
    task automatic forwarded(input integer offset);
        rdno=3;#1;verify(status[8:0]==offset);rdno=0;
        send(10,0);send(5,32'hcafe);
        verify(done && data=='hcafe);
    endtask
    initial begin
        step();rst_n=1;step();
        for(integer n=2;n<=4;n=n+2) begin
            start(n,128);
            for(integer j=n;j<508;j=j+n) begin
                begin_in(n,0);
                step();verify(done && status[2:0]==0);
                if(n==4) verify(data==word_at(j/4));
                else verify(data==((word_at(j/4)>>(8*(j%4)))&16'hffff));
            end
            // 扇区结束, 必须交回 PS. 两字节模式还留两次读.
            begin_in(n,1);forwarded(508);
        end
        start(2,128);
        begin_in(4,1);forwarded(2);
        start(4,128);
        begin_in(1,1);forwarded(4);
        start(4,128);
        begin_in(2,0);step();verify(done && data==(word_at(1)&16'hffff));
        portnum=16'h1f7;begin_in(1,1);forwarded(6);
        portnum=16'h1f0;begin_in(2,1);forwarded(0);
        // 被取消的读留在同一位置, 之后重试还要读同一个值.
        start(4,128);
        begin_in(4,0);drop=1;step();drop=0;verify(!done);
        begin_in(4,0);step();verify(done && data==word_at(1));
        begin_in(1,1);forwarded(8);
        start(2,127);
        begin_in(2,1);forwarded(2);
        start(4,128);rst_n=0;step();rst_n=1;step();
        begin_in(4,1);forwarded(0);
        $display("IDE BRAM 读, 交接, 中断重试和复位通过");
        $finish;
    end
endmodule
