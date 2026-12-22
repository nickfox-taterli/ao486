// 原 IDE 和软驱都按 SD 控制器的协议发请求. 这里把扇区换算成 DDR 行地址.
// 容不下的大硬盘也能用, 每次让主机在交换区里放好至多 16 个扇区.
module disk_engine #(
    parameter integer LINE_BITS = 24
) (
    input wire clk, rst_n,
    input wire remote_disk, host_ack,
    output wire [127:0] status,

    input wire hd_lock, fd_lock,
    output wire hd_wait, fd_wait, hd_grant, fd_grant,
    input wire hd_wr, fd_wr,
    input wire [1:0] hd_reg, fd_reg,
    input wire [31:0] hd_param, fd_param,

    output wire hd_rd_fifo, fd_rd_fifo, hd_wr_fifo, fd_wr_fifo,
    output wire [31:0] to_fifo,
    input wire [31:0] from_hd,
    input wire [7:0] from_fd,

    output wire valid,
    output reg [LINE_BITS-1:0] line,
    output wire [15:0] be,
    output wire [127:0] wdata,
    input wire done,
    input wire [127:0] rdata
);
    localparam IDLE = 0, GRANT = 1, PARAMS = 2, HOST_READ = 3,
               FETCH = 4, SEND = 5, DRAIN = 6, LATCH = 7, STORE = 8, HOST_WRITE = 9;
    localparam [LINE_BITS-1:0] MAILBOX = {{(LINE_BITS-24){1'b0}}, 24'hf7e000};
    reg [3:0] state;
    reg hdd, writing;
    reg [31:0] sector;
    reg [4:0] sectors;
    reg [9:0] remaining;
    reg [3:0] offset;
    reg [127:0] buffer;
    reg [31:0] read_count, write_count;
    wire [1:0] index = hdd ? hd_reg : fd_reg;
    wire [31:0] param_in = hdd ? hd_param : fd_param;
    wire stream = hdd && remote_disk;
    wire last_word = hdd ? offset == 3 : offset == 15;

    assign hd_wait = state != IDLE && !(hdd && state == PARAMS);
    assign fd_wait = state == IDLE ? hd_lock : !(!hdd && state == PARAMS);
    assign hd_grant = state == GRANT && hdd;
    assign fd_grant = state == GRANT && !hdd;
    assign hd_rd_fifo = state == DRAIN && hdd;
    assign fd_rd_fifo = state == DRAIN && !hdd;
    assign hd_wr_fifo = state == SEND && hdd;
    assign fd_wr_fifo = state == SEND && !hdd;
    assign to_fifo = buffer[31:0];

    assign valid = state == FETCH || state == STORE;
    assign be = state == STORE ? 16'hffff : 0;
    assign wdata = buffer;
    assign status = {write_count, read_count, sector, 19'd0, sectors, 1'd0,
                     writing, hdd, state, state == HOST_READ || state == HOST_WRITE};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            hdd <= 0;
            writing <= 0;
            sector <= 0;
            sectors <= 0;
            read_count <= 0;
            write_count <= 0;
        end else case (state)
            IDLE: if (hd_lock || fd_lock) begin
                hdd <= hd_lock;
                state <= GRANT;
            end
            GRANT: state <= PARAMS;
            PARAMS: if (hdd ? hd_wr : fd_wr) begin
                // 0 号是旧 Qsys 的目标地址, 这里由授予总线的那一方决定.
                case (index)
                    1: sector <= param_in;
                    2: sectors <= param_in[4:0];
                    3: begin
                        remaining <= {sectors, 5'd0};
                        line <= stream ? MAILBOX : {sector[LINE_BITS-6:0], 5'd0};
                        offset <= 0;
                        writing <= param_in[0];
                        if (param_in[0]) begin
                            write_count <= write_count + {27'd0, sectors};
                            state <= DRAIN;
                        end else begin
                            read_count <= read_count + {27'd0, sectors};
                            state <= stream ? HOST_READ : FETCH;
                        end
                    end
                endcase
            end
            HOST_READ: if (host_ack) state <= FETCH;
            FETCH: if (done) begin
                buffer <= rdata;
                state <= SEND;
            end
            SEND: begin
                buffer <= hdd ? {32'd0, buffer[127:32]} : {8'd0, buffer[127:8]};
                offset <= last_word ? 0 : offset + 1'b1;
                if (last_word) begin
                    line <= line + 1'b1;
                    remaining <= remaining - 1'b1;
                    state <= remaining == 1 ? IDLE : FETCH;
                end
            end
            // SD 从口在收到读脉冲的下一拍给出数据. 两次读之间要空一拍.
            DRAIN: state <= LATCH;
            LATCH: begin
                buffer <= hdd ? {from_hd, buffer[127:32]} : {from_fd, buffer[127:8]};
                offset <= last_word ? 0 : offset + 1'b1;
                state <= last_word ? STORE : DRAIN;
            end
            STORE: if (done) begin
                line <= line + 1'b1;
                remaining <= remaining - 1'b1;
                state <= remaining == 1 ? (stream ? HOST_WRITE : IDLE) : DRAIN;
            end
            HOST_WRITE: if (host_ack) state <= IDLE;
            default: state <= IDLE;
        endcase
    end
endmodule
