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
    reg read_req = 0, write_req = 0, last_read = 0, last_write = 0;
    (* ASYNC_REG = "TRUE" *) reg [1:0] read_sync = 0, write_sync = 0, ack_sync = 0;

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
            // 每次只翻转其中一路. 这样 DDR 域不必从异步的字节使能猜读写方向.
            if (|be) write_req <= !write_req;
            else read_req <= !read_req;
        end
    end

    // be 全零表示读. 读请求要等返回数据落稳, 写请求只等控制器收下.
    wire want_write = write_sync[1] != last_write;
    wire want_read = read_sync[1] != last_read;
    assign req = calibrated && (want_write || want_read) && !reading;
    always @(posedge ui_clk) begin
        read_sync <= {read_sync[0], read_req};
        write_sync <= {write_sync[0], write_req};
        if (req && accepted) begin
            last_read <= read_sync[1];
            last_write <= write_sync[1];
            if (want_write)
                ack <= !ack;
            else
                reading <= 1;
        end
        if (reading && rd_valid) begin
            rdata <= rd_data;
            ack <= !ack;
            reading <= 0;
        end
    end
endmodule
