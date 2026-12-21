// 只模拟 USER1 在 Capture, Shift 和 Update 时给出的信号.
`timescale 1ns/1ps
module BSCANE2 #(parameter JTAG_CHAIN = 1) (
    output reg TCK = 0, TDI = 0, SEL = 1, CAPTURE = 0, SHIFT = 0, UPDATE = 0,
    input wire TDO,
    output wire DRCK, RESET, RUNTEST, TMS
);
endmodule

module host_port_tb;
    reg clk = 0;
    always #11 clk = !clk;
    wire [7:0] op;
    wire [23:0] addr;
    wire [127:0] wdata;
    reg [6:0] status = 7'h1f;
    reg done = 0;
    reg [127:0] rdata = 0;
    host_port dut(.*);

    task automatic tick;
        begin
            #16.667 dut.user1.TCK = 1;
            #16.667 dut.user1.TCK = 0;
        end
    endtask

    task automatic scan(input [159:0] request, output [159:0] response);
        integer i;
        begin
            dut.user1.CAPTURE = 1;
            tick();
            dut.user1.CAPTURE = 0;
            dut.user1.SHIFT = 1;
            for (i = 0; i < 160; i = i + 1) begin
                dut.user1.TDI = request[i];
                response[i] = dut.user1.TDO;
                tick();
            end
            dut.user1.TDI = 0;
            tick();
            dut.user1.SHIFT = 0;
            dut.user1.UPDATE = 1;
            tick();
            dut.user1.UPDATE = 0;
        end
    endtask

    reg [159:0] request, response;
    reg [127:0] expected;
    integer i, handled = 0;
    always @(posedge clk) if (done && op != 0) handled <= handled + 1;
    initial begin
        #10000000 $fatal(1, "下载器超时");
    end
    initial begin
        // 选 USER1 前 TAP 已有复位和指令移位时钟.
        repeat (5) tick();
        scan(0, response);
        if (response !== {16'ha486, 8'h00, 1'b0, status, 128'b0}) $fatal(1, "初始状态错误");
        for (i = 1; i <= 512; i = i + 1) begin
            request = {8'h02, i[23:0], $random, $random, $random, $random};
            expected = ~request[127:0];
            // 随机改变 TCK 起始相位, 也覆盖读写计数器翻转到 0 的情况.
            #($urandom_range(0, 71));
            scan(request, response);
            fork
                begin
                    wait (op != 0);
                    repeat ($urandom_range(1, 85)) @(negedge clk);
                    if ({op, addr, wdata} !== request) $fatal(1, "整包没有保持到应答");
                    done = 1;
                    rdata = expected;
                    @(negedge clk);
                    done = 0;
                    rdata = 'x;
                end
                begin
                    repeat (64) tick();
                    scan(0, response);
                end
            join
            if (response !== {16'ha486, i[7:0], 1'b0, status, expected} || handled != i)
                $fatal(1, "第 %0d 个应答错了", i);
        end
        // 故意让应答超时. 主机读到旧计数必须能发现, 第二条命令也不能覆盖正在执行的命令.
        scan(request, response);
        repeat (64) tick();
        scan(0, response);
        if (response[143:136] !== 0) $fatal(1, "还没有应答就递增了计数");
        scan({8'h03, 152'd0}, response);
        repeat (64) tick();
        scan(0, response);
        if (!response[135] || {op, addr, wdata} !== request || handled != 512)
            $fatal(1, "主机冲突没有被报告");
        $display("USER1 整包, 应答间隔, 两次计数回绕和超时冲突检查通过");
        $finish;
    end
endmodule
