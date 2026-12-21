// PRX100 上的 CH9350L 通过 115200 8N1 把键鼠报告送过来. 这里只收, 不和它配对.
module ch9350 #(
    parameter integer SYS_HZ = 40000000
) (
    input wire clk, rst_n, rx,
    input wire inject,
    input wire [8:0] test_data,
    output reg [63:0] keys,
    output reg [23:0] mouse,
    output reg keys_valid, mouse_valid,
    output wire [127:0] stats
);
    localparam integer BIT_TIME = (SYS_HZ + 57600) / 115200;
    localparam integer FIRST = BIT_TIME / 2 - 1;
    localparam integer PERIOD = BIT_TIME - 1;
    (* ASYNC_REG = "TRUE" *) reg [1:0] rx_in = 3;
    reg previous = 1;
    always @(posedge clk) begin
        rx_in <= {rx_in[0], rx};
        previous <= rx_in[1];
    end

    reg [9:0] timer;
    reg [3:0] bit_pos;
    reg [7:0] shift;
    reg received, framing_error;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            bit_pos <= 0;
            timer <= 0;
            received <= 0;
            framing_error <= 0;
        end else begin
            received <= 0;
            framing_error <= 0;
            if (bit_pos == 0) begin
                // 停止位坏了以后等真正的下降沿, 避免把残余低电平当成下一字节.
                if (previous && !rx_in[1]) begin
                    bit_pos <= 1;
                    timer <= FIRST[9:0];
                end
            end else if (timer != 0)
                timer <= timer - 1'b1;
            else begin
                timer <= PERIOD[9:0];
                bit_pos <= bit_pos + 1'b1;
                if (bit_pos == 1) begin
                    if (rx_in[1]) bit_pos <= 0;
                end else if (bit_pos == 10) begin
                    received <= rx_in[1];
                    framing_error <= !rx_in[1];
                    bit_pos <= 0;
                end else
                    shift <= {rx_in[1], shift[7:1]};
            end
        end
    end

    // 单独用时常见两种报文. 状态 2 直接给定长 HID, 状态 0 另带长度, 标识, 序号和校验.
    localparam HEAD = 0, AB = 1, OP = 2, LEN = 3, FLAG = 4, PAYLOAD = 5,
               SEQ = 6, SUM = 7, STATUS = 8;
    reg [3:0] state;
    reg [6:0] pos, size;
    reg [1:0] kind;
    reg variable_size;
    reg [7:0] checksum;
    reg [71:0] payload;
    reg [19:0] idle;
    reg [31:0] tail_bytes;
    reg [15:0] errors, key_count, mouse_count, heartbeats;
    reg [31:0] byte_count;
    assign stats = {tail_bytes, heartbeats, errors, mouse_count, key_count, byte_count};

    // 管理口可以把测试报文喂给同一个解析器. 写零会让接收器重新等帧头.
    wire [7:0] data = inject ? test_data[7:0] : shift;
    wire got = inject ? test_data[8] : received;
    wire end_of_data = pos + 1'b1 == size;
    wire packet = got && ((state == PAYLOAD && !variable_size && end_of_data) ||
                          (state == SUM && data == checksum));
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= HEAD;
            idle <= 0;
            byte_count <= 0;
            errors <= 0;
            key_count <= 0;
            mouse_count <= 0;
            heartbeats <= 0;
            keys_valid <= 0;
            mouse_valid <= 0;
            tail_bytes <= 0;
        end else begin
            keys_valid <= 0;
            mouse_valid <= 0;
            if (framing_error || (inject && !test_data[8]) || idle[19]) begin
                state <= HEAD;
                idle <= 0;
                if (framing_error) errors <= errors + 1'b1;
            end else if (!got) begin
                if (state != HEAD) idle <= idle + 1'b1;
            end else begin
                idle <= 0;
                byte_count <= byte_count + 1'b1;
                tail_bytes <= {tail_bytes[23:0], data};
                case (state)
                    HEAD: if (data == 8'h57) state <= AB;
                    AB: state <= data == 8'hab ? OP : data == 8'h57 ? AB : HEAD;
                    OP: begin
                        variable_size <= 0;
                        pos <= 0;
                        checksum <= 0;
                        case (data)
                            8'h01: begin state <= PAYLOAD; kind <= 1; size <= 8; end
                            8'h02: begin state <= PAYLOAD; kind <= 2; size <= 4; end
                            8'h83, 8'h88: begin state <= LEN; variable_size <= 1; end
                            8'h80, 8'h82, 8'h85: state <= STATUS;
                            default: state <= HEAD;
                        endcase
                    end
                    STATUS: begin
                        heartbeats <= heartbeats + 1'b1;
                        state <= HEAD;
                    end
                    LEN: begin
                        if (data >= 6 && data < 72) begin
                            state <= FLAG;
                            size <= data[6:0] - 7'd3;
                        end else begin
                            state <= HEAD;
                            errors <= errors + 1'b1;
                        end
                    end
                    FLAG: begin kind <= data[5:4]; state <= PAYLOAD; end
                    PAYLOAD: begin
                        if (pos < 9) payload[pos[3:0]*8 +: 8] <= data;
                        checksum <= checksum + data;
                        pos <= pos + 1'b1;
                        if (end_of_data) state <= variable_size ? SEQ : HEAD;
                    end
                    SEQ: begin checksum <= checksum + data; state <= SUM; end
                    SUM: begin
                        if (data != checksum) errors <= errors + 1'b1;
                        state <= HEAD;
                    end
                    default: state <= HEAD;
                endcase
                if (packet && kind == 1 && (size == 8 || size == 9)) begin
                    // 9 字节报告开头多了一个报告 ID. 定长格式最后一字节还在串口移位寄存器里.
                    keys <= !variable_size ? {data, payload[55:0]} :
                            size == 9 ? payload[71:8] : payload[63:0];
                    keys_valid <= 1;
                    key_count <= key_count + 1'b1;
                end
                if (packet && kind == 2 && size >= 3 && size <= 5) begin
                    mouse <= size == 5 ? payload[31:8] : payload[23:0];
                    mouse_valid <= 1;
                    mouse_count <= mouse_count + 1'b1;
                end
            end
        end
    end
endmodule
