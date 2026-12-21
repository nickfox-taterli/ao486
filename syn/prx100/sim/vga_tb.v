`timescale 1ns/1ps
module vga_tb;
    reg clk = 0, rst_n = 0;
    always #5 clk = !clk;
    wire active, frame;
    vga #(.FONT_FILE("../../rtl/soc/vga/vga_font.bin")) dut (
        .clk_26(clk), .rst_n(rst_n), .vga_active(active), .vga_frame(frame),
        .sys_read(1'b0), .sys_write(1'b0), .sys_address(8'd0), .sys_writedata(32'd0),
        .io_b_read(1'b0), .io_b_write(1'b0), .io_b_address(4'd0), .io_b_writedata(8'd0),
        .io_c_read(1'b0), .io_c_write(1'b0), .io_c_address(4'd0), .io_c_writedata(8'd0),
        .io_d_read(1'b0), .io_d_write(1'b0), .io_d_address(4'd0), .io_d_writedata(8'd0),
        .mem_read(1'b0), .mem_write(1'b0), .mem_address(17'd0), .mem_writedata(8'd0)
    );
    integer w = 0, h = 0;
    initial begin
        #22 rst_n = 1;
        @(posedge frame);
        @(negedge frame);
        while (!frame) begin
            @(negedge clk);
            if (active) w = w + 1;
            if (!active && w != 0) begin
                if (w != 640) $fatal(1, "可见行宽 %0d", w);
                h = h + 1;
                w = 0;
            end
        end
        if (h != 400) $fatal(1, "可见行数 %0d", h);
        $display("VGA 640x400 OK");
        $finish;
    end
    initial #10000000 $fatal(1, "VGA 帧超时");
endmodule
