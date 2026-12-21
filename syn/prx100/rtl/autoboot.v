// 一块 RAMB36 正好装 4096 个九位字. 分开推断, 防止按一位宽排列时浪费校验位.
module boot_rom (
    input wire clk, enable,
    input wire [17:0] addr,
`ifdef PRX_ETHERNET
    input wire [8:0] shared_q,
`endif
    output wire [8:0] q
);
    wire [314:0] bank;
    reg [5:0] selected;
`ifdef PRX_ETHERNET
    // 前八块独立放在网卡里, 那边已经按低 15 位选好数据.
    localparam FIRST = 8;
    assign bank[71:0] = {8{shared_q}};
`else
    localparam FIRST = 0;
`endif
    genvar i;
    generate for (i = FIRST; i < 35; i = i + 1) begin : banks
        localparam integer TENS = 48 + i / 10, ONES = 48 + i % 10;
        (* rom_style = "block" *) reg [8:0] mem [0:4095];
        reg [8:0] out;
        initial $readmemh({"boot", TENS[7:0], ONES[7:0], ".hex"}, mem);
        always @(posedge clk)
            if (enable && addr[17:12] == i) out <= mem[addr[11:0]];
        assign bank[i*9+:9] = out;
    end endgenerate
    always @(posedge clk) if (enable) selected <= addr[17:12];
    assign q = bank[selected*9+:9];
endmodule

// 上电后临时借用管理口, 解出 BIOS 和软盘. 最后一条命令交还给 JTAG, 以后由主机接管.
module autoboot (
    input wire clk, calibrated,
`ifdef PRX_ETHERNET
    output wire [14:0] shared_addr,
    input wire [8:0] shared_q,
`endif
    output wire busy,
    output wire [7:0] op,
    output wire [23:0] addr,
    output wire [127:0] wdata,
    input wire done,
    input wire [127:0] rdata
);
    localparam INIT = 0, FETCH = 1, LATCH = 2, DECODE = 3, EMIT = 4, READ = 5,
               WRITE = 6, CONFIGURE = 7, POLL = 8, FINISHED = 9;
    localparam FILL = 9'h1fc, ADDRESS = 9'h1fd, REGISTER = 9'h1fe, END_MARK = 9'h1ff;
    reg [3:0] state = INIT;
    reg [17:0] ip = 0;
    wire [8:0] q;
    reg [8:0] token, command;
    reg [2:0] args = 0;
    reg [44:0] param_in;
    wire [44:0] param_next = {param_in[35:0], token};

`ifdef PRX_ETHERNET
    assign shared_addr = ip[14:0];
    boot_rom rom (.clk(clk), .enable(state == FETCH), .addr(ip), .shared_q(shared_q), .q(q));
`else
    boot_rom rom (.clk(clk), .enable(state == FETCH), .addr(ip), .q(q));
`endif

    reg [27:0] pos;
    reg [17:0] distance, left;
    reg [7:0] literal;
    reg [127:0] buffer, cached;
    reg [23:0] cache_addr;
    reg [23:0] remaining;
    reg cache_valid = 0;
    wire [27:0] source = pos - {10'd0, distance};
    wire local_copy = source[27:4] == pos[27:4];
    wire hit = cache_valid && cache_addr == source[27:4];
    wire [127:0] previous = local_copy ? buffer : cached;
    wire [7:0] value = distance == 0 ? literal : previous[source[3:0]*8+:8];

    assign busy = state != FINISHED;
    assign op = state == READ ? 1 : state == WRITE ? 2 : state == POLL ? 3 :
                state == CONFIGURE ? 4 : 0;
    assign addr = state == CONFIGURE ? {11'd0, param_in[44:32]} : state == POLL ? 24'd5 :
                  state == READ ? source[27:4] : pos[27:4] - 1'b1;
    assign wdata = state == CONFIGURE ? {96'd0, param_in[31:0]} : buffer;

    (* ASYNC_REG = "TRUE" *) reg [1:0] ready = 0;
    always @(posedge clk) begin
        ready <= {ready[0], calibrated};
        case (state)
            INIT: if (ready[1]) state <= FETCH;
            FETCH: state <= LATCH;
            LATCH: begin
                token <= q;
                state <= DECODE;
            end
            DECODE: begin
                ip <= ip + 1'b1;
                if (args != 0) begin
                    param_in <= param_next;
                    args <= args - 1'b1;
                    if (args != 1)
                        state <= FETCH;
                    else case (command)
                        REGISTER: state <= CONFIGURE;
                        ADDRESS: begin
                            pos <= {param_next[23:0], 4'b0};
                            cache_valid <= 0;
                            state <= FETCH;
                        end
                        FILL: begin
                            literal <= 0;
                            distance <= 0;
                            left <= param_next[17:0];
                            state <= EMIT;
                        end
                        default: begin
                            distance <= param_next[17:0];
                            left <= {10'd0, command[7:0]} + 18'd4;
                            state <= EMIT;
                        end
                    endcase
                end else if (!token[8]) begin
                    literal <= token[7:0];
                    distance <= 0;
                    left <= 1;
                    state <= EMIT;
                end else if (token == END_MARK)
                    state <= FINISHED;
                else begin
                    command <= token;
                    args <= token == REGISTER ? 5 : token == ADDRESS ? 3 : 2;
                    state <= FETCH;
                end
            end
            // 相邻字节可能重复引用正在拼的这一行. 其它行要等读完再继续.
            EMIT: begin
                if (distance != 0 && !local_copy && !hit)
                    state <= READ;
                else begin
                    buffer[pos[3:0]*8+:8] <= value;
                    pos <= pos + 1'b1;
                    left <= left - 1'b1;
                    if (pos[3:0] == 15) state <= WRITE;
                    else if (left == 1) state <= FETCH;
                end
            end
            READ: if (done) begin
                cached <= rdata;
                cache_addr <= addr;
                cache_valid <= 1;
                state <= EMIT;
            end
            WRITE: if (done) state <= left == 0 ? FETCH : EMIT;
            CONFIGURE: if (done) begin
                remaining <= 24'hffffff;
                state <= addr == 5 ? POLL : FETCH;
            end
            POLL: if (done) begin
                // 跟 DDR 读数共用的总线先锁到本地, 下一拍再决定要不要继续等.
                remaining <= rdata[23:0];
                if (remaining == 0) state <= FETCH;
            end
            default: state <= FINISHED;
        endcase
    end
endmodule
