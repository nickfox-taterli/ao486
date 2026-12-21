`timescale 1ns/1ps
module pit_tb;
    reg clk = 0, rst_n = 0;
    always #5 clk = !clk;
    pit #(.SYS_HZ(31250000)) dut (
        .clk(clk), .rst_n(rst_n), .io_address(2'd0), .io_read(1'b0),
        .io_write(1'b0), .io_writedata(8'd0),
        .speaker_61h_read(1'b0), .speaker_61h_write(1'b0), .speaker_61h_writedata(8'd0),
        .mgmt_write(1'b0), .mgmt_address(1'b0), .mgmt_writedata(32'd0)
    );
    integer cycles = 0;
    always @(posedge dut.system_clock) cycles = cycles + 1;
    initial begin
        #12 rst_n = 1;
        repeat (312500) @(negedge clk);
        if (cycles != 11932) $fatal(1, "PIT 频率不对, 10 ms 计到 %0d", cycles);
        $display("PIT OK");
        $finish;
    end
endmodule
