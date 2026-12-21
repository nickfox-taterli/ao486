`timescale 1ns/1ps
module keyboard_tb;
    reg clk = 0, rst_n = 0, rd = 0, wr = 0, key_push = 0, mouse_push = 0;
    reg [15:0] port;
    reg [7:0] wdata, event_data;
    wire [7:0] speaker = 8'h20;
    wire [63:0] usb_keys = 0;
    wire [23:0] usb_mouse = 0;
    wire keys_valid = 0, mouse_valid = 0;
    wire irq1, irq12, a20, reset_n, key_full, mouse_full, mouse_enabled;
    wire [7:0] rdata;
    always #5 clk = !clk;
    keyboard dut(.*);

    task write_port(input [15:0] addr, input [7:0] val);
        begin
            @(negedge clk);
            port = addr;
            wr = 1;
            wdata = val;
            @(negedge clk);
            wr = 0;
        end
    endtask

    task check(input mouse, input [7:0] val);
        begin
            @(negedge clk);
            while (!(mouse ? irq12 : irq1)) @(negedge clk);
            port = 'h60;
            rd = 1;
            @(negedge clk);
            rd = 0;
            if (rdata !== val) $fatal(1, "读到 %h, 应为 %h", rdata, val);
            repeat (5) @(negedge clk);
        end
    endtask

    initial begin
        #22 rst_n = 1;
        write_port('h64, 'haa);
        check(0, 'h55);
        write_port('h60, 'hff);
        check(0, 'hfa);
        check(0, 'haa);
        write_port('h64, 'hd4);
        write_port('h60, 'hff);
        check(1, 'hfa);
        check(1, 'haa);
        check(1, 'h00);
        write_port('h92, 0);
        if (a20) $fatal(1, "A20 没关");
        write_port('h64, 'hdf);
        if (!a20) $fatal(1, "A20 没开");
        @(negedge clk);
        key_push = 1;
        event_data = 'h1c;
        @(negedge clk);
        event_data = 'hf0;
        @(negedge clk);
        event_data = 'h1c;
        @(negedge clk);
        key_push = 0;
        check(0, 'h1e);
        check(0, 'h9e);
        $display("8042 OK");
        $finish;
    end
    initial #5000 $fatal(1, "键鼠握手超时");
endmodule
