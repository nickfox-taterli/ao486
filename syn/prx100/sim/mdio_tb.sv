// 按线上看到的 MDC 解码, 模拟 PHY 轮流回三组数, 拔掉后应答也要消失.
module mdio_tb #(parameter HALF=11, DELAY=50);
    reg clk = 0;
    always #HALF clk = ~clk;
    wire rst_n, mdc, ok;
    tri1 mdio;
    wire [31:0] id;
    wire [15:0] status;
    prx_mdio dut(clk, rst_n, mdc, mdio, id, status, ok);

    integer pos = 0, reads = 0;
    reg [13:0] request;
    reg [15:0] data;
    reg bit_out = 1;
    reg drive = 0;
    assign mdio = drive ? bit_out : 1'bz;
    // paths.tcl 里按一个 MDC 周期 32 拍, 半周期 16 拍算. 检查实际引脚和采样点.
    time last_edge = 0, last_change = 0;
    always @(dut.drive or dut.value) if (rst_n && (dut.drive || !drive)) begin
        if (last_edge && $time-last_edge < 32*HALF) $fatal(1, "MDIO 保持不足半个周期");
        last_change = $time;
    end
    always @(posedge mdc) begin
        if (pos && $time-last_edge != 64*HALF) $fatal(1, "MDC 周期不对");
        if ($time-last_change < 32*HALF) $fatal(1, "MDIO 建立不足半个周期");
        last_edge = $time;
        if (!rst_n || (pos < 32 && mdio !== 1)) $fatal(1, "preamble");
        if (pos >= 32 && pos < 46) request = {request[12:0], mdio};
        if (pos == 46) begin
            if (request[13:5] !== 9'b0110_00001) $fatal(1, "command");
            case (request[4:0])
                2: data = 16'h001c;
                3: data = 16'hc915;
                17: data = 16'hac00;
                default: $fatal(1, "register");
            endcase
        end
    end
    always @(negedge mdc) if (last_edge && $time-last_edge != 32*HALF)
        $fatal(1, "MDC 高电平长度不对");
    always @(posedge clk) if (dut.active && dut.step >= 47 && dut.timer[4:0] == 12)
        if ($time-last_edge != 56*HALF) $fatal(1, "采样不在上升沿后第 28 拍");
    always @(posedge mdc) begin
        // 真板上 PHY 在上升沿之后就开始换下一位, 不能一直等到下降沿.
        #DELAY;
        drive = reads < 3 && pos >= 46 && pos < 63;
        bit_out = pos == 46 ? 1'b0 : data[62-pos];
        if (pos == 63) reads = reads + 1;
        pos = (pos+1) % 64;
    end
    initial begin
        // 省掉漫长的上电等待.
        #5 dut.power = 21'h0ffffc;
        wait (reads == 3);
        #25;
        if (!ok || id !== 32'h001cc915 || status !== 16'hac00) $fatal(1, "data");
        wait (reads == 6);
        #25;
        if (ok) $fatal(1, "disconnect");
        $display("MDIO 通过, CPU 周期 %0d ns, PHY 延时 %0d ns", HALF*2, DELAY);
        $finish;
    end
    initial #10000000 $fatal(1, "timeout");
endmodule
