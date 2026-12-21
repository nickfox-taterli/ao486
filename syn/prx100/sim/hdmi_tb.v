`timescale 1ns/1ps

// 只在仿真里替代输出原语, 在下降沿检查芯片实际采样的那一组信号.
module ODDR #(parameter DDR_CLK_EDGE = "SAME_EDGE") (
    input C, CE, D1, D2, R, S, output Q
);
    assign Q = C ? D1 : D2;
endmodule

module hdmi_tb;
    reg clk = 0;
    always #5 clk = !clk;
    wire [10:0] x;
    wire [9:0] y;
    wire hs, vs, de, pclk;
    wire [23:0] rgb;
    hdmi dut(clk, 1'b1, 24'h0, x, y, pclk, hs, vs, de, rgb);
    integer i, j;
    initial begin
        for (j = 0; j < 750; j = j + 1)
            for (i = 0; i < 1650; i = i + 1) begin
                @(negedge clk);
                #1;
                if (!pclk || de !== (i < 1280 && j < 720) ||
                    hs !== (i >= 1390 && i < 1430) || vs !== (j >= 725 && j < 730))
                    $fatal(1, "时序不对, x=%0d y=%0d", i, j);
                if (!de && rgb !== 0)
                    $fatal(1, "消隐期还有数据");
                if (j == 100 && i == 880 && rgb !== 24'hff0000)
                    $fatal(1, "红色条位置不对");
            end
        if (x !== 0 || y !== 0) $fatal(1, "帧没有回卷");
        $display("720p60 OK");
        $finish;
    end
endmodule
