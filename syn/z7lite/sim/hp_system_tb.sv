`timescale 1ns/1ps
// 缓存和 HP0 主控一起跑. 从 CPU 侧维护参考内存, 再从 AXI 握手重建 DDR 的内容.
module hp_system_tb;
    bit clk,rst_n;
    always #5 clk=~clk;
    bit [2:0] op;
    bit [3:0] size;
    bit [31:0] address,payload,host_wr_data;
    bit [8:0] early_index,early_offset;
    bit early_data,paging=1,user_access,writable,wp=1,align_check,purge,killed,host_finish,host_wr_en;
    bit [3:0] host_wr_reg;
    wire visible,mapping,fault,done;
    wire [3:0] length;
    wire [63:0] answer;
    wire [31:0] ihits,dhits,ifills,dfills,stores;
    wire [62:0] req;
    wire [35:0] rsp;
    wire busy,arvalid,awvalid,wvalid,rready,bready;
    wire [31:0] araddr,awaddr,wdata;
    wire [3:0] wstrb;
    bit arready,awready,wready,bvalid,rvalid,rlast;
    bit [31:0] rdata;
    bit [1:0] rresp,bresp;
    hp_cache cache(.ddr_req(req),.ddr_rsp(rsp),.*);
    hp_master master(.*);

    // 0 和 3 是同一页, 1 会把它挤出缓存, 2 在显存里. 这四页还会抢同一个页表槽.
    function automatic [14:0] ppn(input [1:0] vpn);
        case(vpn)
            1: ppn=15'h0021;
            2: ppn=15'h400a;
            default: ppn=15'h0001;
        endcase
    endfunction
    function automatic [7:0] offset(input [14:0] page,input [5:0] low);
        offset={page[14],page[5],low};
    endfunction
    function automatic [7:0] index(input [31:0] a);
        if(a[31:27]!=5'b00010 || (a[26:12]!=ppn(0) && a[26:12]!=ppn(1) && a[26:12]!=ppn(2))
           || a[11:6]!=0 || a[1:0]!=0) $fatal(1,"越界的 HP0 地址 %08x",a);
        index=offset(a[26:12],a[5:0]);
    endfunction
    reg [7:0] ddr[0:255],gold[0:255];
    reg [7:0] queue[0:7];
    reg [31:0] words[0:7];
    reg [3:0] masks[0:7];
    integer aw=0,w=0,b=0,remain=0,ptr=0,peak=0;
    bit [31:0] rnd=32'h83190710;
    always @(negedge clk) begin
        rnd={rnd[30:0],rnd[31]^rnd[21]^rnd[1]^rnd[0]};
        arready=rnd[0];
        awready=rnd[1] || rnd[14];
        wready=rnd[2] || rnd[16];
        bvalid=b<aw && b<w && rnd[6:4]==0;
        rvalid=remain>0 && rnd[7];
        rlast=remain==1;
        if(remain>0) rdata={ddr[ptr+3],ddr[ptr+2],ddr[ptr+1],ddr[ptr]};
    end
    always @(posedge clk) if(rst_n) begin
        if(fault || aw-b>7 || w-b>7 || (visible && busy)) $fatal(1,"HP0 计数或等待顺序不对");
        if(aw-b>peak) peak=aw-b;
        if(awvalid && awready) begin queue[aw%8]=index(awaddr); aw=aw+1; end
        if(wvalid && wready) begin words[w%8]=wdata; masks[w%8]=wstrb; w=w+1; end
        if(bvalid) begin
            if(!bready) $fatal(1,"HP0 漏了写应答");
            for(integer j=0;j<4;j=j+1)
                if(masks[b%8][j]) ddr[queue[b%8]+j]=words[b%8][8*j+:8];
            b=b+1;
        end
        if(arvalid && arready) begin
            if(aw!=b || w!=b || remain || araddr[3:0]!=0) $fatal(1,"没排空写就读 DDR");
            ptr=index(araddr); remain=4;
        end
        if(rvalid) begin
            if(!rready) $fatal(1,"HP0 漏了读回包");
            remain=remain-1; ptr=ptr+4;
        end
    end

    integer maps=0,splits=0,pairs=0;
    task automatic step;
        @(negedge clk); #1;
    endtask
    integer posted=0;
    task automatic access_mem(input [1:0] vpn,input [5:0] low,input [2:0] cmd,input integer n);
        integer pos,count,t;
        reg [63:0] expected;
        pos=offset(ppn(vpn),low);
        count=cmd==1 && n>8-low[2:0] ? 8-low[2:0] : n;
        expected=0;
        for(integer j=0;j<count;j=j+1) expected[8*j+:8]=gold[pos+j];
        early_data=rnd[3];
        early_index=rnd[8] ? 0 : 1;
        early_offset=rnd[9] ? low[5:3] : 1;
        step();
        op=cmd; address={9'd0,vpn,15'd0,low}; size=n; payload=rnd;
        writable=cmd==3; #1;
        for(t=0;t<500 && !done;t=t+1) begin
            if(visible) begin
                if(!mapping) $fatal(1,"同一行的请求退回了 PS, op=%d addr=%08x len=%d",cmd,address,n);
                host_wr_en=1; host_wr_reg=8; host_wr_data=ppn(vpn); maps=maps+1;
            end
            step(); host_wr_en=0; #1;
        end
        if(!done || length!=count) $fatal(1,"请求超时或长度不对");
        if(cmd==3) begin
            if(!t) posted=posted+1;
            for(integer j=0;j<n;j=j+1) gold[pos+j]=payload[8*j+:8];
            if(n+low[1:0]>4) splits=splits+1;
        end else begin
            if(cmd==2 && n+low[2:0]>8) pairs=pairs+1;
            if(answer!==expected)
                $fatal(1,"op=%d addr=%08x len=%d, 应为 %016x, 读到 %016x",cmd,address,n,expected,answer);
        end
        step(); op=0; payload=~payload; address=~address;
    endtask
    integer n;
    initial begin
        for(integer i=0;i<256;i=i+1) begin gold[i]=i; ddr[i]=i; end
        step(); rst_n=1; host_wr_en=1; host_wr_reg=7; host_wr_data=1; step(); host_wr_en=0;
        repeat(8193) step();
        for(integer i=0;i<1024;i=i+1) access_mem(0,7,3,4);
        for(integer i=0;i<8192;i=i+1) begin
            n=rnd[11] ? 4 : rnd[12] ? 2 : 1;
            if(n+rnd[19:16]>16) n=1;
            case(rnd[25:24])
                0: access_mem(rnd[27:26],rnd[21:16],1,8);
                1: access_mem(rnd[27:26],rnd[21:16],2,n);
                default: access_mem(rnd[27:26],rnd[21:16],3,n);
            endcase
        end
        // 做一串不同长度的页内写, 让快写也经常遇到排队和同址读.
        for(integer i=0;i<1024;i=i+1) begin
            access_mem(0,i[5:0],3,i[0] ? 1 : 2);
            access_mem(0,{i[5:2],2'b0},2,4);
        end
        for(integer i=0;i<256;i=i+1) access_mem(i[7:6],i[5:0],2,1);
        repeat(500) step();
        if(busy || stores!=b || aw!=b || w!=b || peak!=7 || pairs<100 || maps<4000 || posted<100)
            $fatal(1,"计数或覆盖不对, 峰值 %0d, 拼读 %0d, 换页 %0d, 快写 %0d, 计数 %0d/%0d/%0d/%0d",peak,pairs,maps,posted,stores,aw,w,b);
        for(integer i=0;i<256;i=i+1) if(ddr[i]!==gold[i]) $fatal(1,"DDR 第 %0d 字节不对",i);
        $display("HP0 随机读写通过, 换页 %0d, 拆写 %0d, 拼读 %0d, 快写 %0d, 写应答 %0d",maps,splits,pairs,posted,b);
        $finish;
    end
endmodule
