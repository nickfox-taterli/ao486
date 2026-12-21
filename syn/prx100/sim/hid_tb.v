`timescale 1ns/1ps
module hid_tb;
    reg clk = 0, rst_n = 0;
    reg [63:0] keys;
    reg [23:0] mouse;
    reg keys_valid = 0, mouse_valid = 0;
    reg key_full = 0, mouse_full = 0, mouse_enabled = 1;
    reg host_key = 0, host_mouse = 0;
    reg [7:0] host_byte;
    wire key_push, mouse_push;
    wire [7:0] key_data, mouse_data;
    always #5 clk = !clk;
    hid_set2 dut(.*);
    reg [127:0] keep = 0;
    reg [63:0] moves = 0;
    always @(posedge clk) begin
        if (key_push) keep <= {keep[119:0], key_data};
        if (mouse_push) moves <= {moves[55:0], mouse_data};
    end

    task press(input [63:0] v);
        begin
            @(negedge clk);
            keys = v;
            keys_valid = 1;
            @(negedge clk);
            keys_valid = 0;
            repeat (280) @(posedge clk);
        end
    endtask

    initial begin
        #30 rst_n = 1;
        press('h040002);
        press('h040002);
        press('h01010000);
        press(0);
        if (keep !== 48'h121cf01cf012) $fatal(1, "Shift+A 顺序不对, %h", keep);
        key_full = 1;
        press('h520000);
        key_full = 0;
        wait (key_push);
        @(negedge clk);
        host_key = 1;
        host_byte = 'h1b;
        @(negedge clk);
        host_key = 0;
        repeat (280) @(posedge clk);
        press(0);
        if (keep[47:0] !== 48'he0751be0f075) $fatal(1, "方向键和下载器串码, %h", keep);

        @(negedge clk);
        host_key = 1;
        host_byte = 'hf0;
        @(negedge clk);
        host_key = 0;
        press('h280000);
        @(negedge clk);
        host_key = 1;
        host_byte = 'h1b;
        @(negedge clk);
        host_key = 0;
        repeat (290) @(posedge clk);
        if (keep[23:0] !== 24'hf01b5a) $fatal(1, "拆散了下载器的松键码, %h", keep);

        @(negedge clk);
        mouse = 24'h09ef01;
        mouse_valid = 1;
        @(negedge clk);
        mouse_valid = 0;
        wait (mouse_push);
        @(negedge clk);
        host_mouse = 1;
        host_byte = 8;
        @(negedge clk);
        host_mouse = 0;
        repeat (10) @(posedge clk);
        if (moves !== 32'h39eff708) $fatal(1, "鼠标位移或按键错误, %h", moves);
        $display("USB 键盘组合键, 长按, 松开, FIFO 堵塞, JTAG 插入和鼠标 OK");
        $finish;
    end
    initial #200000 $fatal(1, "超时");
endmodule
