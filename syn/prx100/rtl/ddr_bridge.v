// 一次传一条 16 字节的缓存行. 发起方保持请求到 done, 这样跨时钟时数据不会乱动.
module ddr_bridge (
    input wire clk,
    input wire valid,
    input wire [23:0] line,
    input wire [15:0] be,
    input wire [127:0] wdata,
    output wire done,
    output reg [127:0] rdata,

    input wire ui_clk,
    input wire calibrated,
    output wire req,
    output reg [23:0] req_line,
    output reg [15:0] req_be,
    output reg [127:0] req_data,
    input wire accepted,
    input wire rd_valid,
    input wire [127:0] rd_data
);
    reg busy = 0, request = 0, ack = 0, reading = 0;
    (* ASYNC_REG = "TRUE" *) reg [1:0] req_sync = 0, ack_sync = 0;

    assign done = busy && ack_sync[1] == request;
    always @(posedge clk) begin
        ack_sync <= {ack_sync[0], ack};
        if (done)
            busy <= 0;
        else if (!busy && valid) begin
            busy <= 1;
            req_line <= line;
            req_be <= be;
            req_data <= wdata;
            request <= !request;
        end
    end

    // be 全零表示读. 读请求要等返回数据落稳, 写请求只等控制器收下.
    assign req = calibrated && req_sync[1] != ack && !reading;
    always @(posedge ui_clk) begin
        req_sync <= {req_sync[0], request};
        if (req && accepted) begin
            if (|req_be)
                ack <= req_sync[1];
            else
                reading <= 1;
        end
        if (reading && rd_valid) begin
            rdata <= rd_data;
            ack <= req_sync[1];
            reading <= 0;
        end
    end
endmodule
