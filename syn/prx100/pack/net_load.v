// 在 CPU 保持复位时借用 MAC 的收包槽. 下载器指定对端, 本轮标记和连续的 DDR 范围.
// 线上只收 1 KiB 定长帧, 顺序不对就丢掉. 硬件按本地计数器写, 不接受远端给出的地址.
module prx_net_load (
    input wire clk, allowed, command,
    input wire [127:0] params,
    output wire [127:0] info,
    output wire busy,

    input wire rx_ready,
    input wire [7:0] rx_data,
    output wire [10:0] rx_addr,
    output wire rx_pop,

    output wire [7:0] op,
    output wire [23:0] addr,
    output wire [127:0] wdata,
    input wire done,
    input wire [127:0] rdata
);
    localparam IDLE=0, WAITING=1, HEADER=2, DATA=3, STORE=4, CHECK=5, SKIP=6, ACCEPT=7;
    reg [2:0] state = IDLE;
    reg [3:0] fault = 0;
    reg verify = 0, cancel = 0;
    reg [17:0] block_no = 0, limit = 0;
    reg [23:0] ignored = 0;
    reg [47:0] sender;
    reg [31:0] token;
    reg [10:0] offset;
    reg [271:0] header;
    reg [127:0] data;
    reg [5:0] row;

    assign busy = state != IDLE;
    assign info = {32'h42554c4b, 8'd1, 4'd0, fault, 6'd0, verify, busy,
                   ignored, 6'd0, limit, 6'd0, block_no};
    assign addr = {block_no, row};
    assign op = state == STORE ? 8'd2 : state == CHECK ? 8'd1 : 8'd0;
    assign wdata = data;

    // 包内存读出要一拍. 挂起期间让它一直读下一个字节, 回到 DATA 时刚好能用.
    assign rx_addr = state == WAITING ? 0 :
                     state == HEADER || state == DATA ? offset : offset - 1'b1;
    assign rx_pop = state == SKIP || state == ACCEPT;
    wire transferred = done && (state == CHECK || (state == STORE && !verify));
    always @(posedge clk) begin
        if (busy && command && params == 0) cancel <= 1;
        if (cancel && (op == 0 || done)) begin
            // 正在走 DDR 的操作必须等到应答, 不能把半笔事务交还给 JTAG.
            state <= IDLE;
            cancel <= 0;
            fault <= 3;
        end else case (state)
            IDLE: if (command) begin
                if (params == 0) fault <= 0;
                else if (!allowed || params[46:42] != 0 || params[23:18] != 0 ||
                         params[41:24] > 18'h3d800 || params[17:0] >= params[41:24] ||
                         params[79:48] == 0) fault <= 1;
                else begin
                    sender <= params[127:80];
                    token <= params[79:48];
                    verify <= params[47];
                    limit <= params[41:24];
                    block_no <= params[17:0];
                    fault <= 0;
                    ignored <= 0;
                    state <= WAITING;
                end
            end
            WAITING: if (rx_ready) begin
                // 头 32 字节, 数据 1024 字节, FCS 4 字节. 头前两个字节是 MAC 写的长度.
                // 低字节先到. 目的地址 02:48:60:01:00:42, 类型 88b5h, 类型后是 AO.
                header <= {64'h3144414f4c4b3450, 14'd0, block_no, token,
                           32'h4f41b588, sender, 48'h420001604802, 16'd1060};
                offset <= 1;
                row <= 0;
                state <= HEADER;
            end
            HEADER: begin
                header <= {8'd0, header[271:8]};
                offset <= offset + 1'b1;
                if (rx_data != header[7:0]) state <= SKIP;
                else if (offset == 34) state <= DATA;
            end
            DATA: begin
                data <= {rx_data, data[127:8]};
                offset <= offset + 1'b1;
                // 第一行从偏移 34 到 49. 本拍收到的字节位置是 offset-1.
                if (offset[3:0] == 2) state <= STORE;
            end
            STORE, CHECK: if (done) begin
                if (state == CHECK && rdata != data) begin
                    state <= IDLE;
                    fault <= 2;
                end else if (!transferred) state <= CHECK;
                else begin
                    row <= row + 1'b1;
                    state <= row == 63 ? ACCEPT : DATA;
                end
            end
            SKIP: begin
                ignored <= ignored + 1'b1;
                state <= WAITING;
            end
            ACCEPT: begin
                block_no <= block_no + 1'b1;
                state <= block_no + 1'b1 == limit ? IDLE : WAITING;
            end
            default: state <= IDLE;
        endcase
    end
endmodule
