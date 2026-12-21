// 发包缓存由 PC 填, 请求和应答都拉高后再依次撤掉. 到那之前长度和数据不动.
// 收包先放进八个 2 KiB 槽位. 验完 FCS 再写两字节长度, 最后才放行写指针.
module prx_mac (
    input wire clk,
    input wire tx_write,
    input wire [10:0] tx_addr,
    input wire [7:0] tx_data,
    input wire [10:0] tx_length,
    input wire tx_start, loopback,
    output wire tx_done,

    output wire rx_ready,
    input wire rx_pop,
    input wire [10:0] rx_addr,
    output wire [13:0] frame_addr,
    output wire [13:0] save_addr,
    output wire [7:0] save_data,
    output wire save,
    output wire [15:0] good, bad, overrun,

    input wire net_clk,
    input wire [7:0] rx_byte,
    input wire rx_step, rx_valid, rx_error,
    output reg [7:0] tx_byte = 0,
    output wire tx_valid,
    input wire tx_step
);
    function [31:0] crc_byte;
        input [31:0] last;
        input [7:0] data;
        integer j;
        reg [31:0] c;
        begin
            c = last ^ {24'd0, data};
            for (j=0; j<8; j=j+1)
                c = (c >> 1) ^ (32'hedb88320 & {32{c[0]}});
            crc_byte = c;
        end
    endfunction

    // 发包数据用一块 RAMB18. 每次消费一个字节的同时取下一个.
    localparam WAIT = 0, PREAMBLE = 1, DATA = 2, CHECK = 3, GAP = 4, ACK = 5;
    reg [2:0] tx_state = WAIT;
    reg [10:0] count = 0, length = 0;
    reg [31:0] fcs;
    reg internal = 0, sending = 0;
    wire [10:0] next = count + 1'b1;
    wire [10:0] read_addr = tx_state == DATA ? (tx_step ? next : count) : 0;
    (* ram_style="block" *) reg [7:0] packet [0:2047];
    reg [7:0] q;
    always @(posedge clk)
        if (tx_write) packet[tx_addr] <= tx_data;
    always @(posedge net_clk)
        q <= packet[read_addr];
    wire [7:0] octet = count < length ? q : 8'd0;
    (* ASYNC_REG = "TRUE" *) reg [1:0] request = 0, response = 0, echo = 0;
    reg done = 0;
    // 环回模式在拷贝第一个字节之前就确定了. 同步两拍, 收到发送请求后再取.
    always @(posedge net_clk) begin
        request <= {request[0], tx_start};
        echo <= {echo[0], loopback};
    end
    always @(posedge clk) response <= {response[0], done};
    assign tx_done = response[1];
    assign tx_valid = sending && !internal;

    always @(posedge net_clk) if (tx_step) begin
        sending <= 0;
        tx_byte <= 0;
        case (tx_state)
            WAIT: if (request[1]) begin
                length <= tx_length;
                internal <= echo[1];
                count <= 0;
                tx_state <= PREAMBLE;
            end
            PREAMBLE: begin
                sending <= 1;
                tx_byte <= count == 7 ? 8'hd5 : 8'h55;
                fcs <= 32'hffffffff;
                count <= next;
                if (count == 7) begin
                    count <= 0;
                    tx_state <= DATA;
                end
            end
            DATA: begin
                sending <= 1;
                tx_byte <= octet;
                fcs <= crc_byte(fcs, octet);
                count <= next;
                if (next >= length && next >= 60) begin
                    count <= 0;
                    tx_state <= CHECK;
                end
            end
            CHECK: begin
                sending <= 1;
                tx_byte <= ~fcs[7:0];
                fcs <= {8'd0, fcs[31:8]};
                count <= next;
                if (count == 3) begin
                    count <= 0;
                    tx_state <= GAP;
                end
            end
            GAP: begin
                count <= next;
                if (count == 11) begin
                    internal <= 0;
                    done <= 1;
                    tx_state <= ACK;
                end
            end
            ACK: if (!request[1]) begin
                done <= 0;
                tx_state <= WAIT;
            end
            default: tx_state <= WAIT;
        endcase
    end

    // 指针带一位圈数. 跨时钟只传格雷码, 读完一整帧才弹出.
    reg [3:0] head = 0, tail = 0, published = 0, consumed = 0;
    (* ASYNC_REG = "TRUE" *) reg [3:0] read1 = 0, read2 = 0, write1 = 0, write2 = 0;
    wire [3:0] next_head = head + 1'b1;
    wire [3:0] next_tail = tail + 1'b1;
    wire full = published == (read2 ^ 4'b1100);
    assign rx_ready = write2 != consumed;
    assign frame_addr = {tail[2:0], rx_addr};
    always @(posedge net_clk) begin
        read1 <= consumed;
        read2 <= read1;
    end
    always @(posedge clk) begin
        write1 <= published;
        write2 <= write1;
        if (rx_ready && rx_pop) begin
            tail <= next_tail;
            consumed <= next_tail ^ (next_tail >> 1);
        end
    end

    wire step = internal ? tx_step : rx_step;
    wire valid = internal ? sending : rx_valid;
    wire err = !internal && rx_error;
    wire [7:0] data = internal ? tx_byte : rx_byte;
    localparam HUNT = 0, BODY = 1, LOW = 2, HIGH = 3, DISCARD = 4;
    reg [2:0] state = HUNT;
    reg [2:0] prefix = 0;
    reg [10:0] size = 0;
    reg [31:0] crc;
    reg corrupt;
    wire push = step && state == HIGH;
    wire drop = step && state == HUNT && valid && data == 8'hd5 && prefix >= 5 && !err && full;
    wire fail = step && state == BODY && !valid && (corrupt || err || size < 64 || crc != 32'hdebb20e3);
    assign save = step && ((state == BODY && valid && size < 1522) || state == LOW || state == HIGH);
    assign save_data = state == LOW ? size[7:0] : state == HIGH ? {5'd0, size[10:8]} : data;
    assign save_addr = {head[2:0], state == BODY ? size + 11'd2 : {10'd0, state == HIGH}};
    always @(posedge net_clk) if (step) begin
        case (state)
            HUNT: begin
                if (valid && !err && data == 8'h55)
                    prefix <= (&prefix) ? prefix : prefix + 1'b1;
                else begin
                    prefix <= 0;
                    if (valid) begin
                        state <= DISCARD;
                        if (data == 8'hd5 && prefix >= 5 && !err && !full) begin
                            size <= 0;
                            corrupt <= 0;
                            crc <= 32'hffffffff;
                            state <= BODY;
                        end
                    end
                end
            end
            BODY: if (!valid) state <= fail ? HUNT : LOW;
                  else begin
                      crc <= crc_byte(crc, data);
                      if (err || size >= 1522) corrupt <= 1;
                      if (size < 1522) size <= size + 1'b1;
                  end
            LOW: state <= HIGH;
            HIGH: begin
                head <= next_head;
                published <= next_head ^ (next_head >> 1);
                state <= HUNT;
            end
            default: if (!valid) state <= HUNT;
        endcase
    end
    prx_eth_counter got (.clk(clk), .net_clk(net_clk), .event_in(push), .total(good));
    prx_eth_counter crc_error (.clk(clk), .net_clk(net_clk), .event_in(fail), .total(bad));
    prx_eth_counter lost (.clk(clk), .net_clk(net_clk), .event_in(drop), .total(overrun));
endmodule

// 每帧只有一次事件. 即使在千兆下, 两次翻转间隔也比 PC 时钟长得多.
module prx_eth_counter (
    input wire clk, net_clk, event_in,
    output reg [15:0] total = 0
);
    reg toggle = 0;
    (* ASYNC_REG = "TRUE" *) reg [2:0] sync = 0;
    always @(posedge net_clk) if (event_in) toggle <= !toggle;
    always @(posedge clk) begin
        sync <= {sync[1:0], toggle};
        if (sync[2] != sync[1]) total <= total + 1'b1;
    end
endmodule
