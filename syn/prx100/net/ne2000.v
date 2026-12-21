// 0x300 的 ISA 网卡. PC 总线把 0x310 的 INSW 和 OUTSW 拆成相邻字节,
// 因此 0x310 到 0x313 都访问同一个数据口, 每拍搬一个字节.
module prx_ne2000 #(
    parameter [47:0] MAC = 48'h010001604802
) (
    input wire clk, rst_n,
    input wire [4:0] port,
    input wire rd, wr,
    input wire [7:0] wdata,
    output wire [7:0] rdata,
    output wire irq,
    output wire [13:0] isa_addr, dma_addr,
    output wire isa_wr, dma_wr,
    output wire [7:0] isa_in, dma_in,
    input wire [7:0] isa_out, dma_out,
    output wire tx_write,
    output wire [10:0] tx_addr,
    output wire [7:0] tx_data,
    output reg [10:0] tx_length,
    output reg tx_start,
    output reg loopback,
    input wire tx_done,
    input wire rx_ready,
    output wire rx_pop,
    output reg [10:0] rx_addr,
    input wire [7:0] rx_data,
    output wire [127:0] stats,
    output wire [127:0] debug
);
    reg [7:0] cmd, isr, imr, rcr, tcr, dcr, tsr, rsr;
    reg [7:0] first, stop, boundary, current, tpsr;
    reg [15:0] remote, left, count;
    reg [47:0] address;
    reg [63:0] multicast;
    reg pending;
    reg [15:0] received, sent, missed, filtered, remote_reads, remote_writes, interrupts;
    wire reset = !rst_n || (rd && port == 31);
    wire data = port[4:2] == 4;
    wire packet = remote[15:14] == 1;
    wire [1:0] page = cmd[7:6];
    wire [3:0] index = port[3:0];
    wire command = wr && port == 0;
    wire halt = command && wdata[0];
    wire move = data && (rd || wr) && left != 0;
    wire ring = first >= 8'h40 && stop <= 8'h80 && first < stop;
    wire [15:0] next_remote = remote + 1'b1;
    wire wrap = ring && next_remote == {stop, 8'd0};
    wire tx_cmd = command && wdata[2] && !wdata[0] && !pending;
    wire tx_ok = tpsr >= 8'h40 && tpsr < 8'h80 && count >= 14 && count <= 1518 &&
                 {tpsr, 8'd0} + count <= 16'h8000;
    assign isa_addr = remote[13:0];
    assign isa_wr = wr && move && packet;
    assign isa_in = wdata;
    assign irq = |(isr[6:0] & imr[6:0]);

    // 16 位卡把 PROM 的每个字节放两遍. ISA 探测会查最后的 0x57 标记.
    function [7:0] prom;
        input [3:0] i;
        begin
            if (i < 6) prom = MAC[i*8+:8];
            else prom = i >= 14 ? 8'h57 : 0;
        end
    endfunction
    reg [7:0] answer;
    reg read_ram;
    assign rdata = read_ram ? isa_out : answer;
    always @(posedge clk) if (rd) begin
        read_ram <= data && packet && left != 0;
        answer <= 0;
        if (port == 0) answer <= {cmd[7:3], pending, cmd[1:0]};
        else if (data)
            answer <= left != 0 && remote < 32 ? prom(remote[4:1]) : 8'hff;
        else if (port[4]) answer <= 8'hff;
        else if (page == 1) begin
            if (index >= 8) answer <= multicast[index[2:0]*8+:8];
            else if (index == 7) answer <= current;
            else answer <= address[(index-1)*8+:8];
        end else if (page == 2) case (index)
            1: answer <= first;
            2: answer <= stop;
            3: answer <= boundary;
            4: answer <= tpsr;
            12: answer <= rcr;
            13: answer <= tcr;
            14: answer <= dcr;
            15: answer <= imr;
            default: answer <= 0;
        endcase
        else case (index)
            3: answer <= boundary;
            4: answer <= tsr;
            7: answer <= isr;
            8: answer <= remote[7:0];
            9: answer <= remote[15:8];
            12: answer <= rsr;
            default: answer <= 0;
        endcase
    end

    // A 口由驱动控制, B 口给收发引擎. 等完整数据和四字节包头写好才推进 CURR.
    localparam IDLE=0, LEN0=1, LEN1=2, DEST=3, CHECK=4, HEADER=5, STORE=6,
               PUSH=7, DISCARD=8, TX_PRIME=9, TX_COPY=10, TX_ACK=11;
    reg [3:0] state;
    reg [10:0] pos, size;
    reg [15:0] cursor;
    reg [47:0] dest;
    reg [7:0] following, status;
    reg [5:0] tx_page;
    wire [10:0] step = pos + 1'b1;
    wire [7:0] pages = {5'd0, size[10:8]} + (size[7:0] > 252 ? 8'd2 : 8'd1);
    wire [7:0] amount = stop-first;
    wire [7:0] limit = boundary >= first && boundary < stop ? boundary : stop-1'b1;
    wire [7:0] space = limit >= current ? limit-current : limit-current+amount;
    wire [7:0] after = current + pages;
    wire [7:0] next_page = after >= stop ? after-amount : after;
    wire [15:0] next_byte = cursor + 1'b1;
    wire match = rcr[4] || (dest[0] ? ((&dest) ? rcr[2] : rcr[3]) : dest == address);
    wire listen = !cmd[0] && cmd[1] && !rcr[5] && ring && current >= first && current < stop;
    wire no_room = state == CHECK && match && listen && space < pages;
    wire finish = state == TX_ACK && tx_done;
    wire [15:0] tx_base = {2'd1, tx_page, 8'd0};
    wire [15:0] src = tx_base + {5'd0, step};
    wire [31:0] header = {5'd0, size, following, status};
    assign tx_addr = pos;
    assign tx_data = dma_out;
    // 9 到 10 的状态切换可能短暂解出 11. 请求必须从触发器出来再跨时钟,
    // 否则 MAC 偶尔会在拷贝之前就把上一帧按这次的长度再发一次.
    always @(posedge clk) begin
        if (reset || halt || tx_done) tx_start <= 0;
        else if (state == TX_COPY && step == tx_length) tx_start <= 1;
    end
    assign tx_write = state == TX_COPY;
    assign rx_pop = state == PUSH || state == DISCARD;
    assign dma_addr = state == TX_PRIME ? tx_base[13:0] :
                      state == TX_COPY ? src[13:0] : cursor[13:0];
    assign dma_in = state == HEADER ? header[pos[1:0]*8+:8] : rx_data;
    assign dma_wr = state == HEADER || state == STORE;
    always @* begin
        case (state)
            IDLE: rx_addr = 0;
            LEN0: rx_addr = 1;
            DEST, STORE: rx_addr = pos + 11'd3;
            default: rx_addr = 2;
        endcase
    end

    always @(posedge clk) begin
        if (reset || halt) begin
            state <= IDLE;
            pos <= 0;
            cursor <= 0;
        end else case (state)
            IDLE: begin
                pos <= 0;
                if (pending && !tx_done) state <= TX_PRIME;
                else if (rx_ready) state <= listen ? LEN0 : DISCARD;
            end
            LEN0: begin size[7:0] <= rx_data; state <= LEN1; end
            LEN1: begin size[10:8] <= rx_data[2:0]; state <= DEST; end
            DEST: begin
                dest[pos[2:0]*8+:8] <= rx_data;
                pos <= step;
                if (pos == 5) state <= CHECK;
            end
            CHECK: begin
                if (!match || !listen || space < pages || size < 64 || size > 1522)
                    state <= DISCARD;
                else begin
                    cursor <= {current, 8'd0};
                    following <= next_page;
                    status <= dest[0] ? 8'h21 : 8'h01;
                    pos <= 0;
                    state <= HEADER;
                end
            end
            HEADER: begin
                cursor <= next_byte;
                pos <= step;
                if (pos == 3) begin
                    pos <= 0;
                    state <= STORE;
                end
            end
            STORE: begin
                cursor <= next_byte == {stop, 8'd0} ? {first, 8'd0} : next_byte;
                pos <= step;
                if (step == size) state <= PUSH;
            end
            TX_PRIME: state <= TX_COPY;
            TX_COPY: begin
                pos <= step;
                if (step == tx_length) state <= TX_ACK;
            end
            TX_ACK: if (tx_done) state <= IDLE;
            default: state <= IDLE;
        endcase
    end

    // 同一拍既有驱动清中断又有新帧到达, 新事件要保留下来.
    wire [7:0] clear = wr && page == 0 && port == 7 ? (wdata & 8'h7f) : 0;
    wire rdc = (move && left == 1) || (command && wdata[1] && |wdata[4:3] && left == 0);
    wire [7:0] events = {1'b0, rdc, 1'b0, no_room, tx_cmd && !tx_ok, 1'b0, finish, state == PUSH};
    reg old_irq;
    always @(posedge clk) begin
        if (reset) begin
            cmd <= 8'h21;
            isr <= 8'h80;
            imr <= 0;
            dcr <= 0;
            tcr <= 2;
            rcr <= 8'h20;
            rsr <= 0;
            tsr <= 0;
            tpsr <= 0;
            address <= MAC;
            multicast <= 0;
            left <= 0;
            remote <= 0;
            count <= 0;
            first <= 0;
            stop <= 0;
            boundary <= 0;
            current <= 0;
            pending <= 0;
            loopback <= 0;
            tx_length <= 0;
            tx_page <= 0;
        end else begin
            isr <= (isr & ~clear) | events;
            if (command) begin
                // 只换页不等于停机. Linux 写完组播表会用 20h 回到第 0 页,
                // START 和 STOP 都没写时保留上次状态, 不然第一包 ARP 就收不到了.
                cmd <= {wdata[7:3], 1'b0, |wdata[1:0] ? wdata[1:0] : cmd[1:0]};
                if (wdata[0]) begin
                    pending <= 0;
                    isr[7] <= 1;
                end else if (wdata[1]) isr[7] <= 0;
                if (tx_cmd) begin
                    pending <= tx_ok;
                    tsr <= tx_ok ? 0 : 8'h08;
                    tx_page <= tpsr[5:0];
                    tx_length <= count[10:0];
                    loopback <= |tcr[2:1];
                end
            end else if (wr && !port[4] && page == 1) begin
                if (index >= 8) multicast[index[2:0]*8+:8] <= wdata;
                else if (index == 7) current <= wdata;
                else address[(index-1)*8+:8] <= wdata;
            end else if (wr && !port[4] && page == 0) case (index)
                1: first <= wdata;
                2: stop <= wdata;
                3: boundary <= wdata;
                4: tpsr <= wdata;
                5: count[7:0] <= wdata;
                6: count[15:8] <= wdata;
                8: remote[7:0] <= wdata;
                9: remote[15:8] <= wdata;
                10: left[7:0] <= wdata;
                11: left[15:8] <= wdata;
                12: rcr <= wdata;
                13: tcr <= wdata;
                14: dcr <= wdata;
                15: imr <= wdata & 8'h7f;
                default: ;
            endcase
            if (move) begin
                left <= left - 1'b1;
                remote <= wrap ? {first, 8'd0} : next_remote;
            end
            if (state == PUSH) begin
                current <= following;
                rsr <= status;
            end
            if (finish) begin
                pending <= 0;
                tsr <= 1;
            end
        end
    end

    always @(posedge clk) begin
        old_irq <= irq;
        if (!rst_n) begin
            received <= 0;
            sent <= 0;
            missed <= 0;
            filtered <= 0;
            remote_reads <= 0;
            remote_writes <= 0;
            interrupts <= 0;
        end else begin
            if (irq && !old_irq) interrupts <= interrupts + 1'b1;
            if (move && rd) remote_reads <= remote_reads + 1'b1;
            if (move && wr) remote_writes <= remote_writes + 1'b1;
            if (state == PUSH) received <= received + 1'b1;
            if (finish) sent <= sent + 1'b1;
            if (no_room) missed <= missed + 1'b1;
            if (state == CHECK && !match) filtered <= filtered + 1'b1;
        end
    end
    assign stats = {8'h83, 4'd0, state, interrupts, remote_writes, remote_reads,
                    filtered, missed, sent, received};
    assign debug = {address, stop, first, boundary, current, tcr, rcr, imr, isr, tsr, cmd};
endmodule
