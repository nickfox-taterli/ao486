// 普通端口按小端顺序逐字节访问. 1F0h 的数据寄存器要整笔交给 IDE,
// 否则 INSW 的高字节会误读成错误寄存器.
module pc_io (
    input wire clk,
    input wire rst_n,
    input wire [15:0] av_addr,
    input wire [3:0] av_be,
    input wire [31:0] av_wdata,
    input wire av_read, av_write,
    output wire av_wait,
    output reg av_rvalid,
    output reg [31:0] av_rdata,

    output wire [15:0] port,
    output wire rd, wr,
    output wire [7:0] wdata,
    input wire [7:0] rdata,

    output wire ide_rd, ide_wr,
    output reg [3:0] mask,
    output reg [31:0] word_out,
    input wire [31:0] ide_data
);
    localparam IDLE = 0, STROBE = 1, SAMPLE = 2;
    reg [1:0] state;
    reg [15:2] base;
    reg writing;
    wire [1:0] lane = mask[0] ? 0 : mask[1] ? 1 : mask[2] ? 2 : 3;
    wire [3:0] next_mask = mask & (mask - 1'b1);
    wire ide = base[15:3] == 13'h03e;
    assign port = {base, lane};
    assign av_wait = state != IDLE;
    assign rd = state == STROBE && !ide && !writing;
    assign wr = state == STROBE && !ide && writing;
    assign wdata = word_out[lane*8 +: 8];
    assign ide_rd = state == STROBE && ide && !writing;
    assign ide_wr = state == STROBE && ide && writing;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            av_rvalid <= 0;
            base <= 0;
            mask <= 0;
        end else begin
            av_rvalid <= 0;
            case (state)
                IDLE: if (av_read || av_write) begin
                    base <= av_addr[15:2];
                    mask <= av_be;
                    word_out <= av_wdata;
                    writing <= av_write;
                    state <= STROBE;
                end
                STROBE: state <= SAMPLE;
                SAMPLE: begin
                    if (ide)
                        av_rdata <= ide_data;
                    else
                        av_rdata[lane*8 +: 8] <= rdata;
                    mask <= next_mask;
                    if (ide || next_mask == 0) begin
                        av_rvalid <= !writing;
                        state <= IDLE;
                    end else
                        state <= STROBE;
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
