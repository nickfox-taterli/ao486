// HDMI 时序一直跑, 调试时也能把外部链路和 PC 自己的黑屏分开看.
module hdmi (
    input wire clk,
    input wire bars,
    input wire [23:0] rgb,
    output reg [10:0] x = 0,
    output reg [9:0] y = 0,
    output wire hdmi_clk,
    (* IOB = "TRUE" *) output reg hdmi_hs, hdmi_vs, hdmi_de,
    (* IOB = "TRUE" *) output reg [23:0] hdmi_d
);
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) forward_clk (
        .C(clk), .CE(1'b1), .D1(1'b0), .D2(1'b1), .R(1'b0), .S(1'b0), .Q(hdmi_clk)
    );

    // 白, 黄, 青, 绿, 紫, 红, 蓝, 黑. 首尾各留一条白边方便找裁切.
    wire [2:0] band = x < 160 ? 7 : x < 320 ? 6 : x < 480 ? 3 : x < 640 ? 2 :
                      x < 800 ? 5 : x < 960 ? 4 : x < 1120 ? 1 : 0;
    wire [23:0] pattern = (y == 0 || y == 719 || x == 0 || x == 1279) ?
                          24'hffffff : {{8{band[2]}}, {8{band[1]}}, {8{band[0]}}};
    wire active = x < 1280 && y < 720;
    always @(posedge clk) begin
        if (x == 1649) begin
            x <= 0;
            y <= y == 749 ? 0 : y + 1'b1;
        end else
            x <= x + 1'b1;
        hdmi_hs <= x >= 1390 && x < 1430;
        hdmi_vs <= y >= 725 && y < 730;
        hdmi_de <= active;
        hdmi_d <= !active ? 24'b0 : bars ? pattern : rgb;
    end
endmodule
