`timescale 1ns/1ps
// 一边连续投写, 一边独立拖住 AW, W 和 B. 按实际握手次序核对每笔数据和显存通知.
module hp_writes_tb;
    bit clk, rst_n, run, clear;
    always #5 clk=~clk;
    bit [62:0] req;
    wire [35:0] rsp;
    wire busy,arvalid,awvalid,wvalid,rready,bready;
    wire [31:0] araddr,awaddr,wdata;
    wire [3:0] wstrb;
    bit arready,awready,wready,bvalid,rvalid,rlast;
    bit [31:0] rdata;
    bit [1:0] rresp,bresp;
    wire dirty,saved;
    wire [5:0] first,last;
    hp_master dut(.*);
    vbe_watch screen(.rsp(rsp[34:0]),.*);

    function automatic [24:0] location(input integer n);
        location={n%13==3 ? 4'h8 : 4'h1, n[5:0],n[14:0]};
    endfunction
    function automatic [31:0] value(input integer n);
        value=32'h486a9701*n;
    endfunction
    function automatic [3:0] mask(input integer n);
        mask=1+n%15;
    endfunction

    integer sent=0,addresses=0,words=0,acks=0,full=0,same=0,seen=0;
    bit [31:0] rnd=32'h07102026;
    bit expect_dirty,expect_saved;
    bit [5:0] region,held;
    localparam COUNT=4096;

    initial begin
        repeat(2) @(negedge clk);
        rst_n=1;run=1;clear=1;
        for(integer i=0;i<80000;i++) begin
            if(busy!==(sent>acks) || sent-acks>7 || arvalid || rready)
                $fatal(1,"写队列计数不符, 已发 %d 已收 %d",sent,acks);
            if(dirty!==expect_dirty || saved!==expect_saved || (saved && (first!==held || last!==held)))
                $fatal(1,"显存回包位置不对, 已收 %d",acks);
            if(acks==COUNT && !dirty && !saved) begin
                if(!full || !same || seen<300) $fatal(1,"没有覆盖队满, 同拍收发和显存回包");
                $display("HP0 %0d 笔写, 满 %0d 拍, 同拍收发 %0d 次, 显存 %0d 次通过",sent,full,same,seen);
                $finish;
            end
            if(sent-acks==7) full=full+1;
            if(awvalid!==(addresses<sent) || wvalid!==(words<sent))
                $fatal(1,"地址或数据通道提前丢了请求");
            if(awvalid && awaddr!=={5'b00010,location(addresses),2'b0})
                $fatal(1,"写地址不对, 第 %d 笔",addresses);
            if(wvalid && (wdata!==value(words) || wstrb!==mask(words)))
                $fatal(1,"写数据或使能不对, 第 %d 笔",words);
            rnd={rnd[30:0],rnd[31]^rnd[21]^rnd[1]^rnd[0]};
            awready=rnd[7] || rnd[14];
            wready=rnd[10] || rnd[3];
            bvalid=acks<addresses && acks<words && (rnd[9:8]==0 || !run);
            bresp=acks%103==87 ? 2 : 0;
            req=0;
            if(sent<COUNT && (!busy || rsp[35]) && rnd[5:4]!=0) begin
                if(sent!=acks && (sent-1)%13==3)
                    $fatal(1,"显存写还没收完就又发了请求");
                req={2'b01,location(sent),value(sent),mask(sent)};
            end
            #1;
            if(rsp[33]!==(bvalid && sent-acks==1) || rsp[34]!==(bvalid && bresp[1]) || bready!==busy)
                $fatal(1,"写应答顺序或错误位不符");
            if(bvalid && req[61]) same=same+1;
            expect_saved=run && expect_dirty;
            held=region;
            expect_dirty=run && bvalid && !bresp[1] && acks%13==3;
            if(expect_dirty) begin
                region=acks[5:0];
                seen=seen+1;
            end
            if(awvalid && awready) addresses=addresses+1;
            if(wvalid && wready) words=words+1;
            if(bvalid) acks=acks+1;
            if(req[61]) sent=sent+1;
            @(negedge clk);
            // 软复位后不再发新请求, HP0 仍要收完所有旧应答.
            if(sent==COUNT) run=0;
        end
        $fatal(1,"写队列超时");
    end
endmodule
