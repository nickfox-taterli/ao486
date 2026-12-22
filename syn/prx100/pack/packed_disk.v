// 接在 IDE 的 16 字节请求和 DDR 之间. 压缩盘的每页是 4 KiB, 客机仍按原来的 LBA 访问.
// 只记住上一页的地址. 压缩页先解到软盘后面的暂存区, 可写页直接走 DDR.
module packed_disk (
    input wire clk, rst_n, enable, config_wr,
    input wire [67:0] config_data,
    input wire [7:0] ram_mib,
    output wire [127:0] info, stats,

    input wire req,
    input wire [27:0] vline,
    input wire [15:0] vbe,
    input wire [127:0] vdata,
    output wire ack,
    output wire [127:0] result,

    output wire valid,
    output wire [23:0] line,
    output wire [15:0] be,
    output wire [127:0] wdata,
    input wire done,
    input wire [127:0] rdata
);
    localparam [15:0] LIMIT = 16'hf600, SCRATCH = 16'hf7d0;
    localparam IDLE=0, MAP=1, ENTRY=2, COPY_READ=3, COPY_WRITE=4,
               UNPACK=5, LOAD=6, FLUSH=7, INSTALL=8, DIRECT=9, ZERO=10, STOP=11;
    reg [3:0] state;
    reg [7:0] fault;
    reg [19:0] last, tag;
    reg [15:0] lower, first, cursor;
    reg [31:0] maps, inflates, reads, writes;
    assign info = {32'h5041434b, 8'd1, 8'd0, fault, state, last, cursor, first, lower};
    assign stats = {writes, reads, inflates, maps};

    // 每个表项的低 24 位是 DDR 行地址. 高 8 位是压缩后占的行数, 0 表示原样存放.
    // 全零表项是空页. 新分配的页从 first 开始, 必须按 4 KiB 对齐.
    reg [31:0] entry;
    wire [23:0] base = entry[23:0];
    wire [7:0] length = entry[31:24];
    wire [24:0] bound = {1'b0, base} + (length == 0 ? 25'd256 : {17'd0, length});
    wire original = base[23:8] >= lower && bound <= {1'b0, first, 8'd0};
    wire writable = length == 0 && base[7:0] == 0 && base[23:8] >= first && base[23:8] < cursor;
    wire writing = |vbe;
    wire [19:0] page = vline[27:8];
    wire [23:0] map_line = {ram_mib, 16'd0} + 24'd256 + {6'd0, tag[19:2]};
    reg [23:0] physical;
    reg cached, dirty, zero_page;
    reg [7:0] row;
    wire [15:0] target = writing ? cursor : SCRATCH;

    // DDR 的应答和解压器不同步. 用两只移位寄存器分别凑够一行, 写盘时也借用输出寄存器搬页.
    reg [127:0] src_line, dst_line;
    reg [4:0] src_left, dst_count;
    reg [7:0] fetched;
    wire taking, emitting, complete, failed;
    wire [7:0] decoded;
    wire advance = state == UNPACK && dst_count != 16;
    unpack4k decode (
        .clk(clk), .rst_n(rst_n), .start(state == ENTRY && length != 0),
        .src(src_line[7:0]), .src_valid(advance && src_left != 0), .src_ready(taking),
        .dst(decoded), .dst_valid(emitting), .dst_ready(advance),
        .done(complete), .failed(failed)
    );

    reg request;
    reg [23:0] addr;
    reg [15:0] mask;
    reg [127:0] data;
    always @* begin
        request = 1;
        addr = map_line;
        mask = 0;
        data = dst_line;
        case (state)
            MAP: addr = map_line;
            COPY_READ: addr = base + {16'd0, row};
            LOAD: addr = base + {16'd0, fetched};
            COPY_WRITE, FLUSH: begin
                addr = {target, row};
                mask = 16'hffff;
            end
            INSTALL: begin
                mask = 16'h000f << {tag[1:0], 2'd0};
                data = {4{8'd0, cursor, 8'd0}};
            end
            DIRECT: begin
                addr = physical + {16'd0, vline[7:0]};
                mask = vbe;
                data = vdata;
            end
            default: request = 0;
        endcase
    end
    assign valid = enable ? request : req;
    assign line = enable ? addr : vline[23:0];
    assign be = enable ? mask : vbe;
    assign wdata = enable ? data : vdata;
    assign ack = enable ? (state == ZERO || (state == DIRECT && done)) : done;
    assign result = enable && state == ZERO ? 128'd0 : rdata;

    // 映射有误或写满时停在出错请求上. 不向 BIOS 谎报成功, 管理口仍能取出已经改写的页.
    // rst_n 来自同一时钟的开机寄存器. 只复位控制和计数, 数据在用前写满.
    always @(posedge clk) begin
        if (!rst_n) begin
            state <= IDLE;
            fault <= 0;
            last <= 0;
            lower <= 0;
            first <= 0;
            cursor <= 0;
            cached <= 0;
            maps <= 0;
            inflates <= 0;
            reads <= 0;
            writes <= 0;
        end else case (state)
            IDLE: if (config_wr) begin
                {last, cursor, first, lower} <= config_data;
                cached <= 0;
                if (ram_mib < 16 || ram_mib > 224 ||
                    config_data[15:0] != {ram_mib, 8'd0} + 16'd2 + {6'd0, config_data[67:58]} ||
                    config_data[31:16] < config_data[15:0] || config_data[47:32] < config_data[31:16] ||
                    config_data[47:32] > LIMIT) begin
                    state <= STOP;
                    fault <= 1;
                end
            end else if (enable && req) begin
                if (writing) writes <= writes + 1'b1;
                else reads <= reads + 1'b1;
                if (lower == 0 || page > last) begin
                    state <= STOP;
                    fault <= 2;
                end else if (cached && page == tag && (!writing || dirty)) begin
                    state <= zero_page ? ZERO : DIRECT;
                end else begin
                    tag <= page;
                    cached <= 0;
                    maps <= maps + 1'b1;
                    state <= MAP;
                end
            end
            MAP: if (done) begin
                case (tag[1:0])
                    0: entry <= rdata[31:0];
                    1: entry <= rdata[63:32];
                    2: entry <= rdata[95:64];
                    3: entry <= rdata[127:96];
                endcase
                state <= ENTRY;
            end
            ENTRY: begin
                row <= 0;
                dirty <= writable;
                zero_page <= entry == 0;
                if (entry != 0 && !original && !writable) begin
                    fault <= 3;
                    state <= STOP;
                end else if (writing && !writable && cursor == LIMIT) begin
                    fault <= 4;
                    state <= STOP;
                end else if (length != 0) begin
                    inflates <= inflates + 1'b1;
                    fetched <= 0;
                    src_left <= 0;
                    dst_count <= 0;
                    state <= UNPACK;
                end else if (writing && !writable) begin
                    dst_line <= 0;
                    state <= entry == 0 ? COPY_WRITE : COPY_READ;
                end else begin
                    cached <= 1;
                    physical <= base;
                    state <= entry == 0 ? ZERO : DIRECT;
                end
            end
            COPY_READ: if (done) begin
                dst_line <= rdata;
                state <= COPY_WRITE;
            end
            COPY_WRITE: if (done) begin
                row <= row + 1'b1;
                if (row == 255) state <= INSTALL;
                else if (!zero_page) state <= COPY_READ;
            end
            UNPACK: begin
                if (failed) begin
                    state <= STOP;
                    fault <= 5;
                end else if (dst_count == 16) state <= FLUSH;
                else if (taking && src_left == 0) begin
                    if (fetched == length) begin
                        state <= STOP;
                        fault <= 6;
                    end else state <= LOAD;
                end else begin
                    if (taking) begin
                        src_line <= {8'd0, src_line[127:8]};
                        src_left <= src_left - 1'b1;
                    end
                    if (emitting) begin
                        dst_line <= {decoded, dst_line[127:8]};
                        dst_count <= dst_count + 1'b1;
                    end
                end
            end
            LOAD: if (done) begin
                src_line <= rdata;
                src_left <= 16;
                fetched <= fetched + 1'b1;
                state <= UNPACK;
            end
            FLUSH: if (done) begin
                row <= row + 1'b1;
                dst_count <= 0;
                if (row != 255) state <= UNPACK;
                else if (!complete || fetched != length || src_line != 0) begin
                    state <= STOP;
                    fault <= 7;
                end else if (writing) state <= INSTALL;
                else begin
                    physical <= {SCRATCH, 8'd0};
                    cached <= 1;
                    state <= DIRECT;
                end
            end
            // 全页复制成功才改表. 重复块指向的原数据始终不动.
            INSTALL: if (done) begin
                physical <= {cursor, 8'd0};
                cursor <= cursor + 1'b1;
                cached <= 1;
                dirty <= 1;
                zero_page <= 0;
                state <= DIRECT;
            end
            DIRECT: if (done) state <= IDLE;
            ZERO: state <= IDLE;
            default: state <= state;
        endcase
    end
endmodule
