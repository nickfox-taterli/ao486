// 原理图第 14 页把地址绑成 1. 只读 RTL8211E 的标识和 17 号寄存器, 不改自协商设置.
module prx_mdio (
    input wire clk,
    output wire eth_reset_n,
    output reg eth_mdc = 0,
    inout wire eth_mdio,
    output reg [31:0] phy_id = 0,
    output reg [15:0] phy_status = 0,
    output reg present = 0
);
    // 上电先等约 23 ms, 之后每隔一段时间读一次. MDC 不超过 2 MHz.
    reg [20:0] power = 0;
    reg [15:0] timer = 0;
    always @(posedge clk) begin
        if (!power[20]) power <= power + 1'b1;
        else timer <= timer + 1'b1;
    end
    assign eth_reset_n = power[20];
    wire [5:0] step = timer[10:5];
    wire active = timer[15:11] == 5'h1f;
    reg [1:0] which = 0;
    wire [4:0] addr = which == 0 ? 5'd2 : which == 1 ? 5'd3 : 5'd17;
    wire [15:0] cmd = {4'b0110, 5'd1, addr, 2'b11};
    // 解码计数器后打一拍, 避免进出读窗口时在 MDC 上多出一个窄脉冲.
    always @(posedge clk) eth_mdc <= active && timer[4];
    // 低电平切换输出. 读命令之后留两个周转位, 第二位是 PHY 应答的 0.
    reg drive = 0, value = 1;
    always @(posedge clk) begin
        drive <= active && step < 46;
        value <= step < 32 || cmd[~step[3:0]];
    end
    assign eth_mdio = drive ? value : 1'bz;
    reg ack;
    reg [14:0] shift;
    // PHY 在 MDC 上升沿之后就可以送下一位. 在这次上升沿之前的低电平末端采样.
    always @(posedge clk) if (active && timer[4:0] == 5'd12) begin
        if (step == 47) ack <= !eth_mdio;
        shift <= {shift[13:0], eth_mdio};
        if (step == 63) begin
            which <= which == 2 ? 0 : which + 1'b1;
            if (which == 2) present <= ack;
            if (ack) case (which)
                0: phy_id[31:16] <= {shift, eth_mdio};
                1: phy_id[15:0] <= {shift, eth_mdio};
                default: phy_status <= {shift, eth_mdio};
            endcase
        end
    end
endmodule
