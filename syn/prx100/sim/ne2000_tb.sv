// 让驱动读 PROM, 开中断, 写 TX, 收环形包再读回来. 数据口按 INSW 顺序交替访问.
module ne2000_tb;
    reg clk = 0, net_clk = 0, rst_n = 0;
    always #11 clk = ~clk;
    always #4 net_clk = ~net_clk;
    reg rd = 0, wr = 0;
    reg [4:0] port;
    reg [7:0] value;
    wire [7:0] q, tx;
    wire irq, valid;
    wire [127:0] stats, debug;
    wire [15:0] good, bad, overrun;
    prx_adapter #(.STARTUP(0)) dut (
        .clk(clk), .net_clk(net_clk), .rst_n(rst_n), .boot(1'b0), .boot_addr(15'd0),
        .rd(rd), .wr(wr), .port(port), .wdata(value), .rdata(q), .irq(irq),
        .rx_byte(tx), .rx_valid(valid), .rx_step(1'b1), .rx_error(1'b0),
        .tx_byte(tx), .tx_valid(valid), .tx_step(1'b1),
        .good(good), .bad(bad), .overrun(overrun), .stats(stats), .debug(debug)
    );
    task automatic put(input [4:0] p, input [7:0] b);
        begin
            @(negedge clk); wr=1; value=b; port=p;
            @(negedge clk); wr=0;
        end
    endtask
    task automatic get(input [4:0] p, input [7:0] b);
        begin
            @(negedge clk); rd=1; port=p;
            @(negedge clk); rd=0;
            if (q !== b) $fatal(1, "port %02x expect %02x got %02x",p,b,q);
        end
    endtask
    task automatic transfer(input [15:0] a, input [15:0] n, input write);
        begin
            put(8,a[7:0]); put(9,a[15:8]);
            put(10,n[7:0]); put(11,n[15:8]);
            put(0,write ? 8'h12 : 8'h0a);
        end
    endtask
    localparam [47:0] MAC = 48'h010001604802;
    function automatic [7:0] byte_at(input integer n, input integer kind);
        if (n<6)
            case (kind)
                1: byte_at = 8'hff;
                2: byte_at = 8'h24;
                default: byte_at = MAC[n*8+:8];
            endcase
        else byte_at = n ^ (n>>2) ^ 8'h9c;
    endfunction

    task automatic send(input integer n, input integer kind);
        integer j;
        begin
            put(7,8'h7f);
            transfer(16'h4000,n,1);
            for (j=0; j<n; j=j+1) put(16+(j%2),byte_at(j,kind));
            get(7,8'h40);
            put(7,8'h40);
            put(4,8'h40); put(5,n); put(6,n>>8);
            put(0,8'h26);
            wait(irq);
            repeat (n+40) @(posedge clk);
        end
    endtask
    task automatic receive(input integer n, input integer kind, input integer src, input integer next);
        integer j;
        begin
            get(7,3);
            put(0,8'h62); get(7,next); put(0,8'h22);
            put(7,3);
            if (irq) $fatal(1,"irq clear");
            transfer(src*256,n+4,0);
            get(16,kind ? 8'h21 : 8'h01); get(17,next);
            get(16,n+4); get(17,(n+4)>>8);
            for (j=0; j<n; j=j+1) get(16+(j%2),byte_at(j,kind));
            get(7,8'h40); put(7,8'h40);
        end
    endtask
    integer i;
    initial begin
        repeat(5) @(negedge clk);
        rst_n = 1;
        get(0,8'h21); get(31,8'hff); get(7,8'h80);
        put(14,8'h49);
        transfer(0,32,0);
        for (i=0; i<32; i=i+1)
            get(16+(i%2),i<12 ? MAC[(i/2)*8+:8] : i>=28 ? 8'h57 : 8'h00);
        get(7,8'h40);
        put(0,8'h21); put(1,8'h4c); put(2,8'h80); put(3,8'h7e);
        put(0,8'h61);
        for (i=0; i<6; i=i+1) get(i+1,MAC[i*8+:8]);
        put(0,8'h60); get(0,8'h61);
        put(7,8'h7f); put(0,8'h22);
        put(12,4); put(13,0); put(15,8'h1b);
        // Linux 装好组播表后只写 60h 和 20h 切页, 接收器仍然应该处于启动状态.
        put(0,8'h60); get(0,8'h62); put(0,8'h20); get(0,8'h22);
        // 从末页跨回起点, 整个数据包逐字节比较, 也要读对两个字节的长度.
        send(1514,0); receive(1514,0,8'h7f,8'h51);
        put(3,8'h50);
        send(60,1); receive(60,1,8'h51,8'h52);
        send(60,2); get(7,2); put(7,2);
        if (stats[63:48] != 1) $fatal(1,"filter");
        // 环只有一个空页时不能盖住未读数据. 到边界后清中断再做内部环回.
        put(3,8'h53);
        send(600,0); get(7,8'h12); put(7,8'h12);
        put(3,8'h51); put(13,2);
        send(252,0); receive(252,0,8'h52,8'h54);
        if (bad || overrun || good != 5 || stats[47:0] !== 48'h0001_0005_0003)
            $fatal(1,"stats %x",stats);
        // 不让超出 16 KiB 的发送穿进其他 RAM.
        put(4,8'h7f); put(5,0); put(6,2); put(0,8'h26);
        get(7,8); get(4,8);
        $display("NE2000 + IRQ10 + ring + DMA PASS");
        $finish;
    end
    initial #2000000 $fatal(1, "timeout, %x %x",stats,debug);
endmodule
