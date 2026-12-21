// 原理图第 14 页把地址绑成 1. 整机只读 RTL8211E 的标识和 17 号寄存器.
module prx_mdio (
    input wire clk,
`ifdef PRX_RATE_PROBE
    input wire [1:0] rate,
`endif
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
`ifdef PRX_RATE_PROBE
    // 独立探针才能改速率. 只向交换机通告选中的全双工能力, 不强行关闭自协商.
    // 1, 2, 3 分别是十兆, 百兆, 千兆. 0 恢复自动. 等一整帧结束才进入下一步.
    reg [1:0] chosen = 0, stage = 0;
    wire [15:0] gigabit = chosen == 0 || chosen == 3 ? 16'h0200 : 16'd0;
    wire [15:0] modes = chosen == 1 ? 16'h0041 : chosen == 2 ? 16'h0101 :
                        chosen == 3 ? 16'h0001 : 16'h0141;
    wire [4:0] target = stage == 1 ? 5'd9 : stage == 2 ? 5'd4 : 5'd0;
    wire [15:0] send = stage == 1 ? gigabit : stage == 2 ? modes : 16'h1200;
    wire [31:0] frame = {4'b0101, 5'd1, target, 2'b10, send};
    always @(posedge clk) if (active && timer[10:0] == 11'h7ff) begin
        if (stage != 0)
            stage <= stage + 1'b1;
        else if (chosen != rate && present && phy_id == 32'h001cc915) begin
            chosen <= rate;
            stage <= 1;
        end
    end
    wire writing = stage != 0;
`else
    wire writing = 0;
`endif
    // 解码计数器后打一拍, 避免进出读窗口时在 MDC 上多出一个窄脉冲.
    always @(posedge clk) eth_mdc <= active && timer[4];
    // 低电平切换输出. 读命令之后留两个周转位, 第二位是 PHY 应答的 0.
    reg drive = 0, value = 1;
    always @(posedge clk) begin
        drive <= active && step < 46;
        value <= step < 32 || cmd[~step[3:0]];
`ifdef PRX_RATE_PROBE
        if (writing) begin
            drive <= active;
            value <= step < 32 || frame[~step[4:0]];
        end
`endif
    end
    assign eth_mdio = drive ? value : 1'bz;
    reg ack;
    reg [14:0] shift;
    // PHY 在 MDC 上升沿之后就可以送下一位. 在这次上升沿之前的低电平末端采样.
    always @(posedge clk) if (active && !writing && timer[4:0] == 5'd12) begin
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
