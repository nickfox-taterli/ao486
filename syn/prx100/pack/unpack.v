// 解一块 4096 字节的无帧头 LZ4. 读一个字节前先等上游, 写一个字节前先等下游.
// 位置只在输出被收下时才往前走, 所以距离为 1 的重复串也能边写边读.
module unpack4k (
    input wire clk, rst_n, start,
    input wire [7:0] src,
    input wire src_valid,
    output wire src_ready,
    output wire [7:0] dst,
    output wire dst_valid,
    input wire dst_ready,
    output wire done, failed
);
    localparam IDLE=0, TOKEN=1, LIT_LEN=2, LITERAL=3, DIST_LO=4, DIST_HI=5,
               RUN_LEN=6, ADDRESS=7, MATCH=8, FINISH=9, ERROR=10;
    reg [3:0] state, code;
    reg [11:0] pos, distance;
    reg [12:0] remaining;
    wire [12:0] extended = remaining + {5'd0, src};

    (* ram_style = "block" *) reg [7:0] history [0:4095];
    reg [7:0] previous;
    wire [11:0] lookup = pos - distance;
    assign src_ready = state == TOKEN || state == LIT_LEN || state == DIST_LO ||
                       state == DIST_HI || state == RUN_LEN || (state == LITERAL && dst_ready);
    assign dst = state == MATCH ? previous : src;
    assign dst_valid = state == MATCH || (state == LITERAL && src_valid);
    assign done = state == FINISH;
    assign failed = state == ERROR;
    wire put_byte = dst_valid && dst_ready;
    always @(posedge clk) begin
        if (state == ADDRESS) previous <= history[lookup];
        if (put_byte) history[pos] <= dst;
    end

    // rst_n 来自同一时钟的开机寄存器. 只复位控制和计数, 数据在用前写满.
    always @(posedge clk) begin
        if (!rst_n) begin
            state <= IDLE;
            pos <= 0;
        end else if (start) begin
            state <= TOKEN;
            pos <= 0;
        end else begin
            case (state)
                TOKEN: if (src_valid) begin
                    code <= src[3:0];
                    remaining <= {9'd0, src[7:4]};
                    state <= src[7:4] == 15 ? LIT_LEN : src[7:4] == 0 ? DIST_LO : LITERAL;
                end
                LIT_LEN, RUN_LEN: if (src_valid) begin
                    remaining <= extended;
                    if (extended > 4096) state <= ERROR;
                    else if (src != 255) state <= state == LIT_LEN ? LITERAL : ADDRESS;
                end
                LITERAL, MATCH: if (put_byte) begin
                    pos <= pos + 1'b1;
                    remaining <= remaining - 1'b1;
                    if (pos == 4095)
                        state <= remaining == 1 && state == LITERAL ? FINISH : ERROR;
                    else if (remaining == 1)
                        state <= state == MATCH ? TOKEN : DIST_LO;
                    else if (state == MATCH) state <= ADDRESS;
                end
                DIST_LO: if (src_valid) begin
                    distance[7:0] <= src;
                    state <= DIST_HI;
                end
                DIST_HI: if (src_valid) begin
                    distance[11:8] <= src[3:0];
                    remaining <= {9'd0, code} + 13'd4;
                    // 不允许从本块尚未写过的字节取数据.
                    if ({src, distance[7:0]} == 0 || {src, distance[7:0]} > {4'd0, pos})
                        state <= ERROR;
                    else state <= code == 15 ? RUN_LEN : ADDRESS;
                end
                ADDRESS: state <= MATCH;
                default: state <= state;
            endcase
        end
    end
endmodule
