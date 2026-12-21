// 发往虚拟网线, 核对前导, 补零和主机 zlib 单独算出的 FCS. 再从另一块时钟下弹出整帧.
module mac_tb;
    reg clk = 0, net_clk = 0;
    always #11 clk = ~clk;
    always #4 net_clk = ~net_clk;
    reg tx_write = 0, start = 0, loopback = 0, rx_pop = 0, slow = 0;
    reg [10:0] tx_addr, length, rx_addr;
    reg [7:0] tx_data;
    wire tx_done, ready, save, tx_valid;
    wire [15:0] good, bad, overrun;
    wire [13:0] frame_addr, save_addr;
    wire [7:0] save_data, tx_byte;
    reg half = 0, flip = 0, error = 0;
    reg [7:0] frames [0:16383];
    integer at = 0, sent = 0, size;
    reg [31:0] fcs;
    wire step = !slow || half;
    wire [7:0] rx_byte = tx_byte ^ (flip && at == 20);
    always @(posedge net_clk) begin
        half <= !half;
        if (save) frames[save_addr] <= save_data;
        if (step && tx_valid) begin
            if (loopback) $fatal(1, "loopback on wire");
            if (at < 7 && tx_byte !== 8'h55) $fatal(1, "preamble");
            if (at == 7 && tx_byte !== 8'hd5) $fatal(1, "SFD");
            if (at >= 8 && at < length+8 && tx_byte !== pattern(at-8)) $fatal(1, "payload %d",at);
            if (at >= length+8 && at < size+8 && tx_byte !== 0) $fatal(1, "padding");
            if (at >= size+8 && tx_byte !== fcs[(at-size-8)*8+:8]) $fatal(1, "FCS %d",at);
            at <= at + 1;
        end else if (step && at != 0) begin
            if (at != size+12) $fatal(1, "length");
            at <= 0;
            sent <= sent + 1;
        end
    end
    function automatic [7:0] pattern(input integer i);
        pattern = (i*17) ^ 8'h5a;
    endfunction
    prx_mac dut(clk,tx_write,tx_addr,tx_data,length,start,loopback,tx_done,
        ready,rx_pop,rx_addr,frame_addr,save_addr,save_data,save,good,bad,overrun,
        net_clk,rx_byte,step,tx_valid,error && at == 18,tx_byte,tx_valid,step);

    task automatic send(input integer n, input [31:0] expected);
        integer i, old;
        begin
            old = sent;
            length = n;
            size = n < 60 ? 60 : n;
            fcs = expected;
            for (i=0; i<n; i=i+1) begin
                @(negedge clk);
                tx_write = 1;
                tx_addr = i;
                tx_data = pattern(i);
            end
            @(negedge clk);
            tx_write = 0;
            start = 1;
            wait(tx_done);
            @(negedge clk);
            start = 0;
            wait(!tx_done);
            repeat(5) @(negedge clk);
            if (sent != old+!loopback) $fatal(1, "tx count");
        end
    endtask
    task automatic pop(input integer n);
        integer i;
        reg [7:0] expected;
        begin
            if (!ready) $fatal(1, "frame missing");
            for (i=0; i<size+6; i=i+1) begin
                rx_addr = i;
                #1;
                if (i==0) expected=size+4;
                else if (i==1) expected=(size+4)>>8;
                else if (i<n+2) expected=pattern(i-2);
                else if (i<size+2) expected=0;
                else expected=fcs[(i-size-2)*8+:8];
                if (frames[frame_addr] !== expected) $fatal(1, "rx %d",i);
            end
            @(negedge clk);
            rx_pop = 1;
            @(negedge clk);
            rx_pop = 0;
            repeat (5) @(negedge clk);
        end
    endtask
    integer k;
    initial begin
        send(14,32'hacf807bc); pop(14);
        send(1514,32'h0c993dda); pop(1514);
        flip = 1;
        send(60,32'ha0d4d29b);
        flip = 0;
        error = 1;
        send(61,32'h8aca774e);
        error = 0;
        if (bad!=2 || ready) $fatal(1, "bad %d",bad);
        slow = 1;
        send(1514,32'h0c993dda); pop(1514);
        loopback = 1;
        send(61,32'h8aca774e); pop(61);
        loopback = 0;
        slow = 0;
        for (k=0; k<10; k=k+1) send(100,32'h523c2403);
        if (overrun!=2) $fatal(1, "overrun");
        for (k=0; k<8; k=k+1) pop(100);
        for (k=0; k<32; k=k+1) begin
            send(64,32'h43038a4a); pop(64);
        end
        if (ready || good!=44 || bad!=2 || overrun!=2) $fatal(1, "final");
        $display("MAC + FCS + 8 slots PASS");
        $finish;
    end
    initial #1000000 $fatal(1, "timeout");
endmodule
