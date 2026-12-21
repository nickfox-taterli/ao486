// 板上晶振是 50 MHz. DDR 用 100 MHz 和 200 MHz, 另外给 PC 留一路.
module clocks #(
    parameter PC_DIV = 40
) (
    input wire clk50,
    output wire sys100,
    output wire ref200,
    output wire pc_clk,
    output wire pixel_clk,
    output wire locked,
    output wire video_locked
);
    wire feedback, clk100_raw, clk200_raw, pc_raw;
    PLLE2_BASE #(
        .CLKIN1_PERIOD(20.0), .DIVCLK_DIVIDE(1), .CLKFBOUT_MULT(20),
        .CLKOUT0_DIVIDE(10), .CLKOUT1_DIVIDE(5), .CLKOUT2_DIVIDE(PC_DIV)
    ) sys_pll (
        .CLKIN1(clk50), .CLKFBIN(feedback), .CLKFBOUT(feedback),
        .CLKOUT0(clk100_raw), .CLKOUT1(clk200_raw), .CLKOUT2(pc_raw),
        .LOCKED(locked), .PWRDWN(1'b0), .RST(1'b0)
    );
    BUFG sys_buf (.I(clk100_raw), .O(sys100));
    BUFG ref_buf (.I(clk200_raw), .O(ref200));
    BUFG pc_buf  (.I(pc_raw),     .O(pc_clk));

    // 50 * 37.125 / 2 / 12.5 = 74.25 MHz, 供 720p60 单独使用.
    wire pixel_fb, pixel_raw;
    MMCME2_BASE #(
        .CLKIN1_PERIOD(20.0), .DIVCLK_DIVIDE(2),
        .CLKFBOUT_MULT_F(37.125), .CLKOUT0_DIVIDE_F(12.5)
    ) pixel_pll (
        .CLKIN1(clk50), .CLKFBIN(pixel_fb), .CLKFBOUT(pixel_fb),
        .CLKOUT0(pixel_raw), .LOCKED(video_locked), .PWRDWN(1'b0), .RST(1'b0)
    );
    BUFG pixel_buf (.I(pixel_raw), .O(pixel_clk));
endmodule
