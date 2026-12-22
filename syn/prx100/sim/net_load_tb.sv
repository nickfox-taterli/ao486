// 真正走 MAC 的 FCS 和八个收包槽. PC 时钟下随机推迟 DDR 应答, 逐行核对数据.
module net_load_tb;
    reg clk = 0, net_clk = 0, allowed = 1, command = 0;
    always #10 clk = !clk;
    always #4 net_clk = !net_clk;
    reg [127:0] params, rdata;
    wire [127:0] info, wdata;
    wire [23:0] addr;
    wire [7:0] op, rx_data;
    wire busy, rx_ready, rx_pop;
    wire [10:0] rx_addr;
    reg done = 0;

    prx_net_load dut(.*);
    reg [7:0] octet;
    reg valid = 0;
    wire [15:0] good, bad, overrun;
    prx_adapter #(.STARTUP(0)) card (
        .clk(clk), .net_clk(net_clk), .rst_n(1'b0), .boot(1'b0), .boot_addr(15'd0),
        .rd(1'b0), .wr(1'b0), .port(5'd0), .wdata(8'd0),
        .loading(busy), .load_pop(rx_pop), .load_addr(rx_addr),
        .load_ready(rx_ready), .load_byte(rx_data),
        .rx_byte(octet), .rx_valid(valid), .rx_step(1'b1), .rx_error(1'b0),
        .tx_step(1'b1), .good(good), .bad(bad), .overrun(overrun)
    );

    localparam [47:0] SENDER = 48'h567812efcdab;
    localparam [31:0] TOKEN = 32'h473a6d5b;
    localparam [23:0] FIRST = 24'h033449;
    function automatic [7:0] pattern(input integer block_id, input integer pos);
        pattern = pos*91 + (pos>>5) + 37*block_id;
    endfunction
    task automatic send(input [31:0] block_id, input integer corrupt);
        reg [255:0] header;
        reg [31:0] crc;
        integer i, j, length;
        begin
            header = {64'h3144414f4c4b3450, block_id, TOKEN, 32'h4f41b588, SENDER, 48'h420001604802};
            if (corrupt == 1) header[48] = !header[48];
            if (corrupt == 2) header[128] = !header[128];
            crc = '1;
            length = corrupt == 4 ? 1055 : 1056;
            for (i=-8; i<length; i=i+1) begin
                @(negedge net_clk);
                valid = 1;
                if (i < 0) octet = i == -1 ? 8'hd5 : 8'h55;
                else begin
                    octet = i < 32 ? header[i*8+:8] : pattern(block_id,i-32);
                    for (j=0; j<8; j=j+1)
                        crc = (crc>>1) ^ ((crc[0]^octet[j]) ? 32'hedb88320 : 0);
                end
            end
            for (i=0; i<4; i=i+1) begin
                @(negedge net_clk);
                octet = ~crc[i*8+:8] ^ (corrupt == 3);
            end
            @(negedge net_clk);
            valid = 0;
            repeat(14) @(negedge net_clk);
        end
    endtask
    task automatic setup(input [127:0] values);
        begin
            @(negedge clk);
            command = 1;
            params = values;
            @(negedge clk);
            command = 0;
        end
    endtask

    integer writes = 0, reads = 0, j, countdown = 0;
    reg [7:0] last_op;
    reg [23:0] last_addr;
    reg [127:0] expected;
    reg damage = 0;
    always @(negedge clk) begin
        done = 0;
        if (countdown == 0 && op != 0) begin
            countdown = 5 + $urandom_range(0,11);
            last_op = op;
            last_addr = addr;
            for (j=0; j<16; j=j+1)
                expected[j*8+:8] = pattern(addr>>6,(addr%64)*16+j);
        end
        if (countdown != 0) begin
            if (last_op !== op || last_addr !== addr || wdata !== expected)
                $fatal(1, "unstable %x addr %x expected %h got %h",op,addr,expected,wdata);
            countdown = countdown-1;
            if (countdown == 0) begin
                if (op == 1) begin
                    if (addr != FIRST*64+reads) $fatal(1,"read %x",addr);
                    reads = reads+1;
                    rdata = expected ^ damage;
                end else begin
                    if (op != 2 || addr != FIRST*64+writes) $fatal(1,"write %x",addr);
                    writes = writes+1;
                end
                done = 1;
            end
        end
    end

    localparam [127:0] PARAMS = {SENDER,TOKEN,1'b1,23'(FIRST+3),FIRST};
    initial begin
        repeat(10) @(posedge clk);
        allowed = 0;
        setup(PARAMS);
        if (busy || info[83:80]!=1) $fatal(1,"running");
        allowed = 1;
        setup({SENDER,TOKEN,24'h03d801,FIRST});
        if (busy || info[83:80]!=1) $fatal(1,"range");
        setup(PARAMS);
        if (info[127:72] !== 56'h42554c4b010003) $fatal(1,"status %x",info);
        repeat(8) @(negedge net_clk);
        send(FIRST,1);
        send(FIRST,2);
        send(FIRST,3);
        send(FIRST,4);
        send(FIRST+1,0);
        send(FIRST,0);
        send(FIRST,0);
        send(FIRST+1,0);
        send(FIRST+2,0);
        wait(!busy);
        repeat(10) @(posedge clk);
        if (good!==8 || bad!==1 || overrun!==0 || rx_ready || info[71:48]!==5 ||
            info[23:0]!==FIRST+3 || reads!=192 || writes!=192) $fatal(1,"stats %x",info);
        writes=0;
        reads=0;
        // 取消时仍要等当前写应答. 下一轮先碰到旧包, 换标记后才能继续.
        setup(PARAMS);
        repeat(8) @(negedge net_clk);
        send(FIRST,0);
        wait(op==2);
        setup(0);
        wait(!busy);
        if (info[83:80]!=3 || writes!=1 || reads!=0) $fatal(1,"cancel %x",info);
        writes=0;
        setup({SENDER,TOKEN+1'b1,24'(FIRST+1),FIRST});
        wait(info[71:48]==1);
        setup(0);
        wait(!busy);
        setup({SENDER,TOKEN,24'(FIRST+1),FIRST});
        repeat(8) @(negedge net_clk);
        send(FIRST,0);
        wait(!busy);
        if (writes!=64 || reads!=0 || info[83:80]!=0) $fatal(1,"write only");
        writes=0;
        damage=1;
        setup(PARAMS);
        repeat(8) @(negedge net_clk);
        send(FIRST,0);
        wait(!busy);
        if (info[83:80]!=2 || writes!=1 || reads!=1) $fatal(1,"verify");
        $display("网线装盘通过, 覆盖 FCS, 帧长, 来源, 重复, 乱序, 逐行回读, 取消和坏数据");
        $finish;
    end
    initial #600000 $fatal(1,"timeout %x rx=%d bad=%d",info,good,bad);
endmodule
