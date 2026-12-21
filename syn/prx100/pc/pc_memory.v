// ao486 的突发地址只给一次. 这里一行最多攒四拍, 跨行就拆开,
// 显存还得逐字节走, 读一次会改 VGA 平面锁存器.
module pc_memory (
    input wire clk,
    input wire rst_n,
    input wire [7:0] ram_mib,
    input wire a20,
    input wire [31:0] av_addr, av_wdata,
    input wire [3:0] av_be,
    input wire [2:0] av_burst,
    input wire av_read, av_write,
    output wire av_wait,
    output reg av_rvalid,
    output reg [31:0] av_rdata,

    output wire valid,
    output wire [23:0] line,
    output reg [15:0] be,
    output reg [127:0] wdata,
    input wire done,
    input wire [127:0] rdata,
    input wire other_write,
    input wire [23:0] other_line,
    output wire [127:0] cache_stats,

    output wire [16:0] vga_addr,
    output wire vga_read, vga_write,
    output wire [7:0] vga_wdata,
    input wire [7:0] vga_rdata
);
    localparam IDLE = 0, READ_LINE = 1, SEND = 2, COLLECT = 3,
               WRITE_LINE = 4, VGA_BYTE = 5, VGA_LATCH = 6;
    reg [2:0] state;
    reg [31:0] addr;
    reg [2:0] left;
    reg [127:0] data;
    reg [3:0] byte_mask, first_mask;
    reg [31:0] vga_word;
    reg writing;

    function is_vga(input [31:0] a);
        // A20 关着时, 1A0000 也要走 VGA 的读写锁存器.
        is_vga = a[31:21] == 0 && (!a[20] || !a20) && a[19:17] == 5;
    endfunction

    // CPU 复位取指在 FFFFFFF0, 和 F0000 段共用那份 BIOS.
    wire alias_rom = addr[31:16] == 16'hffff;
    wire mapped = alias_rom || addr[31:20] < {4'd0, ram_mib};
    assign line = alias_rom ? {8'd0, 4'hf, addr[15:4]} :
                             {addr[27:21], addr[20] && a20, addr[19:4]};
    // BIOS 和不少老系统没开一级缓存. 在 DDR 前留 4 KiB 直写缓存,
    // 按翻译后的物理地址查, 显存和越界访问都不进来.
    wire [7:0] index = line[7:0];
    (* ram_style = "distributed" *) reg [15:0] tags [0:255];
    reg [255:0] present;
    wire [127:0] cached;
    wire invalidate = other_write && other_line[23:16] < ram_mib;
    wire hit = present[index] && tags[index] == line[23:8] &&
               !(invalidate && other_line == line);
    wire fill = done && state == READ_LINE;
    wire store = done && state == WRITE_LINE;
    wire replace_line = fill || (store && &be);
    // DDR 回来的那拍只锁存 data. SEND 的第一拍地址还没动, 刚好把这一行写进缓存.
    // 这样异步总线不用直连分布式 RAM 的写口, CPU 收第一个字的时间也不变.
    reg save_fill;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) save_fill <= 0;
        else save_fill <= fill;
    wire [127:0] update = save_fill ? data : wdata;
    assign valid = mapped && ((state == READ_LINE && !hit) || (state == WRITE_LINE && |be));
    genvar byte_id;
    generate for (byte_id = 0; byte_id < 16; byte_id = byte_id + 1) begin : lanes
        // 部分写只更新已经命中的行. 缺的字节不能拿旧数据凑数.
        (* ram_style = "distributed" *) reg [7:0] bytes [0:255];
        always @(posedge clk)
            if (save_fill || (store && (&be || (hit && be[byte_id]))))
                bytes[index] <= update[byte_id*8 +: 8];
        assign cached[byte_id*8 +: 8] = bytes[index];
    end endgenerate
    always @(posedge clk)
        if (replace_line) tags[index] <= line[23:8];

    reg [31:0] hits, misses, stores, invalidations;
    assign cache_stats = {invalidations, stores, misses, hits};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            present <= 0;
            hits <= 0;
            misses <= 0;
            stores <= 0;
            invalidations <= 0;
        end else begin
            // DMA 和下载器跟 CPU 轮流用 DDR, 同一拍不会同时完成两笔写.
            if (invalidate) begin
                present[other_line[7:0]] <= 0;
                invalidations <= invalidations + 1'b1;
            end else if (replace_line)
                present[index] <= 1;
            if (state == READ_LINE && mapped && hit) hits <= hits + 1'b1;
            if (fill) misses <= misses + 1'b1;
            if (store) stores <= stores + 1'b1;
        end
    end
    assign av_wait = state != IDLE && state != COLLECT;

    wire [1:0] lane = byte_mask[0] ? 0 : byte_mask[1] ? 1 : byte_mask[2] ? 2 : 3;
    wire [3:0] next_mask = byte_mask & (byte_mask - 1'b1);
    assign vga_addr = {addr[16:2], lane};
    assign vga_read = state == VGA_BYTE && !writing;
    assign vga_write = state == VGA_BYTE && writing && |byte_mask;
    assign vga_wdata = vga_word[lane*8 +: 8];
    wire [31:0] next_addr = addr + 32'd4;
    wire [31:0] incoming = state == IDLE ? av_addr : next_addr;
    wire [2:0] beats = state == IDLE ? av_burst : left;
    wire [1:0] slot = incoming[3:2];

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            av_rvalid <= 0;
            be <= 0;
            addr <= 0;
            left <= 0;
        end else begin
            av_rvalid <= 0;
            case (state)
                IDLE, COLLECT: begin
                    if (av_write) begin
                        writing <= 1;
                        addr <= incoming;
                        left <= beats - 1'b1;
                        if (is_vga(incoming)) begin
                            byte_mask <= av_be;
                            vga_word <= av_wdata;
                            state <= VGA_BYTE;
                        end else begin
                            wdata[slot*32 +: 32] <= av_wdata;
                            be[slot*4 +: 4] <= av_be;
                            state <= slot == 3 || beats == 1 ? WRITE_LINE : COLLECT;
                        end
                    end else if (state == IDLE && av_read) begin
                        writing <= 0;
                        addr <= av_addr;
                        left <= av_burst;
                        byte_mask <= av_be;
                        first_mask <= av_be;
                        state <= is_vga(av_addr) ? VGA_BYTE : READ_LINE;
                    end
                end
                WRITE_LINE: if (!mapped || !(|be) || done) begin
                    be <= 0;
                    state <= left == 0 ? IDLE : COLLECT;
                end
                READ_LINE: if (!mapped || hit || done) begin
                    data <= !mapped ? {128{1'b1}} : hit ? cached : rdata;
                    state <= SEND;
                end
                SEND: begin
                    av_rdata <= data[addr[3:2]*32 +: 32];
                    av_rvalid <= 1;
                    addr <= next_addr;
                    left <= left - 1'b1;
                    if (left == 1)
                        state <= IDLE;
                    else if (is_vga(next_addr)) begin
                        byte_mask <= first_mask;
                        state <= VGA_BYTE;
                    end else if (addr[3:2] == 3)
                        state <= READ_LINE;
                end
                VGA_BYTE: begin
                    if (!writing)
                        state <= VGA_LATCH;
                    else begin
                        byte_mask <= next_mask;
                        if (next_mask == 0)
                            state <= left == 0 ? IDLE : COLLECT;
                    end
                end
                VGA_LATCH: begin
                    av_rdata[lane*8 +: 8] <= vga_rdata;
                    byte_mask <= next_mask;
                    state <= VGA_BYTE;
                    if (next_mask == 0) begin
                        av_rvalid <= 1;
                        left <= left - 1'b1;
                        addr <= next_addr;
                        byte_mask <= first_mask;
                        if (left == 1)
                            state <= IDLE;
                        else if (!is_vga(next_addr))
                            state <= READ_LINE;
                    end
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
