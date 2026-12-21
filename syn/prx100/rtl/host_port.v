// 走下载器的 USER1 链, 不占用板上串口. 先移低位, 最后多移一位退出 Shift-DR.
module host_port (
    input wire clk,
    input wire [6:0] status,
    output reg [7:0] op = 0,
    output reg [23:0] addr,
    output reg [127:0] wdata,
    input wire done,
    input wire [127:0] rdata
);
    wire capture, shift, update, sel, tdi, tck;
    reg [160:0] scan;
    reg [159:0] command;
    reg request = 0;
    reg complete = 0;
    reg [127:0] reply = 0;
    reg [7:0] count = 0;
    reg overflow = 0;
    (* ASYNC_REG = "TRUE" *) reg [2:0] ack = 0;
    (* ASYNC_REG = "TRUE" *) reg [7:0] flags_in = 0, flags = 0;
    reg [127:0] result = 0;
    wire [31:0] info = {16'ha486, count, flags};

    BSCANE2 #(.JTAG_CHAIN(1)) user1 (
        .TCK(tck), .TDI(tdi), .TDO(scan[0]), .SEL(sel),
        .CAPTURE(capture), .SHIFT(shift), .UPDATE(update),
        .DRCK(), .RESET(), .RUNTEST(), .TMS()
    );

    always @(posedge tck) begin
        // 各状态位只供观察. 回包另走一次握手, 在 TCK 域同时更新数据和序号.
        flags_in <= {overflow, status};
        flags <= flags_in;
        ack <= {ack[1:0], complete};
        if (ack[2] != ack[1]) begin
            result <= reply;
            count <= count + 1'b1;
        end
        if (sel && capture)
            scan <= {1'b0, info, result};
        else if (sel && shift)
            scan <= {tdi, scan[160:1]};
        else if (sel && update && scan[159:152] != 0) begin
            command <= scan[159:0];
            request <= !request;
        end
    end

    // 整包一直锁到下次 Update-DR. 命令间隔至少 161 个 TCK, 主机隔一包取回读数.
    (* ASYNC_REG = "TRUE" *) reg [2:0] sync = 0;
    always @(posedge clk) begin
        sync <= {sync[1:0], request};
        if (op != 0 && done) begin
            reply <= rdata;
            complete <= !complete;
            op <= 0;
        end
        if (sync[2] != sync[1]) begin
            if (op != 0)
                overflow <= 1;
            else
                {op, addr, wdata} <= command;
        end
    end
endmodule
