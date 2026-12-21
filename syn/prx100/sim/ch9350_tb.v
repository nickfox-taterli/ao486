`timescale 1ns/1ps
module ch9350_tb;
    reg clk = 0, rst_n = 0, rx = 1, inject = 0;
    reg [8:0] test_data;
    wire [63:0] keys;
    wire [23:0] mouse;
    wire keys_valid, mouse_valid;
    wire [127:0] stats;
    always #12.5 clk = !clk;
    ch9350 dut (.*);

    // 发送端单独计时, 每一位约 8.68 微秒, 不刻意对齐 FPGA 时钟.
    task send(input [7:0] val, input stop_bit);
        integer i;
        begin
            rx = 0;
            #8681;
            for (i = 0; i < 8; i = i + 1) begin
                rx = val[i];
                #8681;
            end
            rx = stop_bit;
            #8681;
            rx = 1;
            #8681;
        end
    endtask
    task put(input [7:0] val);
        begin
            @(negedge clk);
            inject = 1;
            test_data = {1'b1, val};
            @(negedge clk);
            inject = 0;
        end
    endtask
    integer n, k = 0, m = 0;
    always @(posedge clk) begin
        if (keys_valid) k = k + 1;
        if (mouse_valid) m = m + 1;
    end
    initial begin
        #67 rst_n = 1;
        #171;
        // 假起始位不能算进字节数.
        rx = 0;
        #1400 rx = 1;
        #10000;
        send('h57,1); send('hab,1); send(1,1);
        send(2,1); send(0,1); send(4,1);
        repeat (4) send(0,1);
        send('h2c,1);
        if (keys !== 64'h2c00000000040002 || k != 1 || stats[31:0] != 11)
            $fatal(1, "串口解码失败, %h %h", keys, stats);
        send('h57,1); send('hab,1); send(2,1);
        send(1,1); send('hf0,1); send(6,1); send(0,1);
        if (mouse !== 24'h06f001 || m != 1) $fatal(1, "相对鼠标报文错了");
        send('h57,1); send('hab,0);
        repeat (1000) @(posedge clk);
        if (stats[79:64] == 0) $fatal(1, "没识别错误的停止位");
        // 帧中断掉, 等待接收器重新找帧头.
        put('h57); put('hab); put('h01); put('h34);
        repeat (525000) @(posedge clk);
        put('h57); put('hab); put('h82); put('haf);
        if (stats[95:80] != 1) $fatal(1, "断帧后没识别心跳");
        for (n = 0; n < 2; n = n + 1) begin
            put('h57); put('hab); put('h88); put(11); put('h12);
            put(1); put(0); put(5); repeat (5) put(0);
            put('hff); put(n ? 5 : 6);
        end
        put('h57); put('hab); put('h83); put(8); put('h23);
        put(1); put(2); put(8); put('hfa); put(0); put(3); put(8);
        @(posedge clk);
        @(negedge clk);
        if (k != 2 || keys !== 64'h50001 || m != 2 || mouse !== 24'hfa0802)
            $fatal(1, "带校验的报文解析不对, %h %h %h", keys, mouse, stats);
        $display("CH9350L 串口, 停止位, 超时, 按键, 鼠标和校验 OK");
        $finish;
    end
    initial #20000000 $fatal(1, "超时");
endmodule
