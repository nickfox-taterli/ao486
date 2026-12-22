// 所有 PC 外设都用同一个时钟. 上位机先释放外设, 初始化 CMOS 和磁盘, 最后再放开 CPU.
module pc #(
    parameter integer SYS_HZ = 1000000000 / 22,
    parameter FONT_FILE = "../../rtl/soc/vga/vga_font.bin"
) (
    input wire clk, usb_tx,
    input wire [7:0] op,
    input wire [23:0] addr,
    input wire [127:0] wdata,
    output wire host_done,
    output reg [127:0] host_data,

    output wire mem_valid,
    output wire [23:0] mem_line,
    output wire [15:0] mem_be,
    output wire [127:0] mem_wdata,
    input wire mem_done,
    input wire [127:0] mem_rdata,

    output wire frame, active,
    output wire [23:0] rgb,
    input wire [127:0] video_status,
`ifdef PRX_ETHERNET
    output wire net_enabled, net_rd, net_wr,
    output wire [4:0] net_port,
    output wire [7:0] net_write,
    input wire [7:0] net_read,
    input wire net_irq,
    input wire [127:0] net_phy, net_stats, net_debug,
`endif
`ifdef PRX_PACKED
    output wire load_allowed,
`endif
    output wire bars, running,
    output wire [2:0] indicators
);
    reg [15:0] control = 0;
    wire rst_n = control[0];
    assign running = control[1] && rst_n;
    assign bars = !running || control[3];
    wire [7:0] ram_mib = control[15:8];
    wire remote_disk = control[2];
    wire reg_wr = op == 4;
    wire reg_rd = op == 3;
    wire host_mem = op == 1 || op == 2;
    always @(posedge clk)
        if (reg_wr && addr == 0)
            control <= wdata[15:0];

    wire [127:0] trace;
    wire a20, reset_n;
    wire cpu_reset_n = running && reset_n;
    wire interrupt_do, interrupt_done;
    wire [7:0] interrupt_vector;
    wire [31:0] av_addr, av_wdata, av_rdata;
    wire [3:0] av_be;
    wire [2:0] av_burst;
    wire av_read, av_write, av_wait, av_rvalid;
    wire [15:0] io_addr;
    wire [3:0] io_be;
    wire [31:0] io_wdata, io_rdata;
    wire io_read, io_write, io_wait, io_rvalid;
    ao486 cpu (
        .clk(clk), .rst_n(cpu_reset_n), .trace(trace),
        .interrupt_do(interrupt_do), .interrupt_vector(interrupt_vector), .interrupt_done(interrupt_done),
        .avm_address(av_addr), .avm_writedata(av_wdata), .avm_byteenable(av_be),
        .avm_burstcount(av_burst), .avm_read(av_read), .avm_write(av_write),
        .avm_waitrequest(av_wait), .avm_readdatavalid(av_rvalid), .avm_readdata(av_rdata),
        .avalon_io_address(io_addr), .avalon_io_byteenable(io_be),
        .avalon_io_read(io_read), .avalon_io_write(io_write), .avalon_io_writedata(io_wdata),
        .avalon_io_waitrequest(io_wait), .avalon_io_readdatavalid(io_rvalid), .avalon_io_readdata(io_rdata)
    );

    wire cpu_valid, cpu_done;
    wire [23:0] cpu_line;
    wire [15:0] cpu_be;
    wire [127:0] cpu_data, cache_stats;
    wire [16:0] vga_addr;
    wire vga_read, vga_write;
    wire [7:0] vga_wdata, vga_rdata;
    pc_memory ram (
        .clk(clk), .rst_n(cpu_reset_n), .ram_mib(ram_mib), .a20(a20),
        .av_addr(av_addr), .av_wdata(av_wdata), .av_be(av_be), .av_burst(av_burst),
        .av_read(av_read), .av_write(av_write), .av_wait(av_wait),
        .av_rvalid(av_rvalid), .av_rdata(av_rdata),
        .valid(cpu_valid), .line(cpu_line), .be(cpu_be), .wdata(cpu_data),
        .done(cpu_done), .rdata(mem_rdata),
        .other_write(mem_done && !cpu_done && |mem_be), .other_line(mem_line), .cache_stats(cache_stats),
        .vga_addr(vga_addr), .vga_read(vga_read), .vga_write(vga_write),
        .vga_wdata(vga_wdata), .vga_rdata(vga_rdata)
    );

    wire [15:0] port;
    wire rd, wr, ide_rd, ide_wr;
    wire [7:0] out_byte, in_byte;
    wire [3:0] mask;
    wire [31:0] word_out, ide_data;
    pc_io ports (
        .clk(clk), .rst_n(cpu_reset_n), .av_addr(io_addr), .av_be(io_be), .av_wdata(io_wdata),
        .av_read(io_read), .av_write(io_write), .av_wait(io_wait),
        .av_rvalid(io_rvalid), .av_rdata(io_rdata), .port(port), .rd(rd), .wr(wr),
        .wdata(out_byte), .rdata(in_byte), .ide_rd(ide_rd), .ide_wr(ide_wr),
        .mask(mask), .word_out(word_out), .ide_data(ide_data)
    );

    wire irq0, irq1, irq4, irq6, irq8, irq12, irq14;
`ifdef PRX_ETHERNET
    assign net_enabled = control[4] && rst_n;
    wire sel_net = net_enabled && port[15:5] == 11'h018;
    assign net_rd = rd && sel_net;
    assign net_wr = wr && sel_net;
    assign net_write = out_byte;
    assign net_port = port[4:0];
    wire irq10 = net_enabled && net_irq;
`else
    wire irq10 = 1'b0;
`endif
    wire [15:0] irq = {1'b0, irq14, 1'b0, irq12, 1'b0, irq10, 1'b0, irq8, 1'b0, irq6,
                       1'b0, irq4, 2'd0, irq1, irq0};
    wire [7:0] pic_master, pic_slave, pit_q, rtc_q, speaker, key_q, uart_q, storage_q;
    wire sel_pic = port[15:1] == 15'h10;
    wire sel_slave = port[15:1] == 15'h50;
    wire sel_pit = port[15:2] == 14'h10;
    wire sel_rtc = port[15:1] == 15'h38;
    wire sel_key = port[15:3] == 13'hc || port[15:4] == 12'h009;
    wire sel_uart = port[15:3] == 13'h7f;
    wire sel_b = port[15:4] == 12'h03b;
    wire sel_c = port[15:4] == 12'h03c;
    wire sel_d = port[15:4] == 12'h03d;
    wire [7:0] vga_b, vga_c, vga_d;
    assign in_byte = sel_pic ? pic_master : sel_slave ? pic_slave : sel_pit ? pit_q :
                     sel_rtc ? rtc_q : sel_key ? key_q : sel_uart ? uart_q :
`ifdef PRX_ETHERNET
                     sel_net ? net_read :
`endif
                     sel_b ? vga_b : sel_c ? vga_c : sel_d ? vga_d : storage_q;
    pic irq_controller (
        .clk(clk), .rst_n(rst_n),
        .master_address(port[0]), .master_read(rd && sel_pic), .master_write(wr && sel_pic),
        .master_writedata(out_byte), .master_readdata(pic_master),
        .slave_address(port[0]), .slave_read(rd && sel_slave), .slave_write(wr && sel_slave),
        .slave_writedata(out_byte), .slave_readdata(pic_slave),
        .interrupt_input(irq), .interrupt_do(interrupt_do),
        .interrupt_vector(interrupt_vector), .interrupt_done(interrupt_done)
    );
    pit #(.SYS_HZ(SYS_HZ)) timers (
        .clk(clk), .rst_n(rst_n), .irq(irq0),
        .io_address(port[1:0]), .io_read(rd && sel_pit), .io_write(wr && sel_pit),
        .io_writedata(out_byte), .io_readdata(pit_q),
        .speaker_61h_read(rd && port == 16'h61), .speaker_61h_write(wr && port == 16'h61),
        .speaker_61h_writedata(out_byte), .speaker_61h_readdata(speaker),
        .speaker_enable(), .speaker_out(),
        .mgmt_address(1'b0), .mgmt_write(1'b0), .mgmt_writedata(32'd0)
    );
    rtc real_time_clock (
        .clk(clk), .rst_n(rst_n), .irq(irq8),
        .io_address(port[0]), .io_read(rd && sel_rtc), .io_write(wr && sel_rtc),
        .io_writedata(out_byte), .io_readdata(rtc_q),
        .mgmt_address(addr[7:0]), .mgmt_write(reg_wr && addr[23:8] == 1), .mgmt_writedata(wdata[31:0])
    );

    wire key_full, mouse_full, mouse_enabled;
    wire [63:0] usb_keys;
    wire [23:0] usb_mouse;
    wire keys_valid, mouse_valid;
    wire [127:0] usb_stats;
    ch9350 #(.SYS_HZ(SYS_HZ)) usb (
        .clk(clk), .rst_n(rst_n), .rx(usb_tx), .keys(usb_keys), .mouse(usb_mouse),
        .keys_valid(keys_valid), .mouse_valid(mouse_valid), .stats(usb_stats),
        .inject(reg_wr && addr == 10), .test_data(wdata[8:0])
    );
    keyboard input_devices (
        .clk(clk), .rst_n(rst_n), .port(port), .rd(rd), .wr(wr),
        .wdata(out_byte), .rdata(key_q), .speaker(speaker),
        .irq1(irq1), .irq12(irq12), .a20(a20), .reset_n(reset_n),
        .usb_keys(usb_keys), .usb_mouse(usb_mouse), .keys_valid(keys_valid), .mouse_valid(mouse_valid),
        .key_push(reg_wr && addr == 6 && !wdata[8]), .mouse_push(reg_wr && addr == 6 && wdata[8]),
        .event_data(wdata[7:0]), .key_full(key_full), .mouse_full(mouse_full), .mouse_enabled(mouse_enabled)
    );
    wire [31:0] console;
    serial_port com1 (
        .clk(clk), .rst_n(rst_n), .port(port), .rd(rd), .wr(wr),
        .wdata(out_byte), .rdata(uart_q), .irq(irq4),
        .put(reg_wr && addr == 7), .take(reg_rd && addr == 7),
        .rx_data(wdata[7:0]), .console(console)
    );

    wire disk_valid, disk_done, dma_valid, dma_done;
    wire [23:0] disk_line, dma_line;
    wire [15:0] disk_be, dma_be;
    wire [127:0] disk_data, dma_data, disk_status;
`ifdef PRX_PACKED
    // 未启用压缩盘时硬盘和软驱都照旧. 复用 IDE 给出的整行读写, 保留完整的 4 GiB 地址.
    wire virtual_valid, virtual_done;
    wire [27:0] virtual_line;
    wire [15:0] virtual_be;
    wire [127:0] virtual_data, virtual_reply, pack_info, pack_stats;
    packed_disk volume (
        .clk(clk), .rst_n(rst_n), .enable(control[5] && disk_status[5]),
        .config_wr(reg_wr && addr == 14 && !running), .config_data(wdata[67:0]), .ram_mib(ram_mib),
        .info(pack_info), .stats(pack_stats),
        .req(virtual_valid), .vline(virtual_line), .vbe(virtual_be), .vdata(virtual_data),
        .ack(virtual_done), .result(virtual_reply),
        .valid(disk_valid), .line(disk_line), .be(disk_be), .wdata(disk_data),
        .done(disk_done), .rdata(mem_rdata)
    );
    storage #(.LINE_BITS(28)) drives (
`else
    storage drives (
`endif
        .clk(clk), .rst_n(rst_n), .port(port), .rd(rd), .wr(wr), .wdata(out_byte), .rdata(storage_q),
        .ide_rd(ide_rd), .ide_wr(ide_wr), .mask(mask), .word_out(word_out), .ide_data(ide_data),
        .irq6(irq6), .irq14(irq14), .mgmt_addr(addr[11:0]), .mgmt_data(wdata[31:0]), .mgmt_wr(reg_wr),
        .remote_disk(remote_disk), .host_ack(reg_wr && addr == 3), .status(disk_status),
`ifdef PRX_PACKED
        .valid(virtual_valid), .line(virtual_line), .be(virtual_be), .data(virtual_data),
        .done(virtual_done), .ram_data(virtual_reply),
`else
        .valid(disk_valid), .line(disk_line), .be(disk_be), .data(disk_data),
        .done(disk_done), .ram_data(mem_rdata),
`endif
        .dma_valid(dma_valid), .dma_line(dma_line),
        .dma_be(dma_be), .dma_data(dma_data), .dma_done(dma_done)
    );

    wire blank_n;
    wire [23:0] raw_rgb;
    assign rgb = blank_n ? raw_rgb : 24'd0;
    vga #(.FONT_FILE(FONT_FILE)) display (
        .clk_26(clk), .rst_n(rst_n), .vga_frame(frame), .vga_active(active),
        .sys_address(8'd0), .sys_read(1'b0), .sys_write(1'b0), .sys_writedata(32'd0), .sys_readdata(),
        .io_b_address(port[3:0]), .io_b_read(rd && sel_b), .io_b_write(wr && sel_b),
        .io_b_writedata(out_byte), .io_b_readdata(vga_b),
        .io_c_address(port[3:0]), .io_c_read(rd && sel_c), .io_c_write(wr && sel_c),
        .io_c_writedata(out_byte), .io_c_readdata(vga_c),
        .io_d_address(port[3:0]), .io_d_read(rd && sel_d), .io_d_write(wr && sel_d),
        .io_d_writedata(out_byte), .io_d_readdata(vga_d),
        .mem_address(vga_addr), .mem_read(vga_read), .mem_write(vga_write),
        .mem_writedata(vga_wdata), .mem_readdata(vga_rdata),
        .vga_clock(), .vga_sync_n(), .vga_blank_n(blank_n), .vga_horiz_sync(), .vga_vert_sync(),
        .vga_r(raw_rgb[23:16]), .vga_g(raw_rgb[15:8]), .vga_b(raw_rgb[7:0])
    );

    // 事务开始后一直保留归属, 哪怕这时有更高优先级的请求进来.
    localparam NONE = 0, HOST = 1, DMA = 2, DISK = 3, CPU = 4, CLEAR = 5;
    reg [2:0] owner = NONE;
    reg [23:0] clear_left = 0;
    reg host_reply = 0;
    reg [127:0] host_line;
`ifdef PRX_PACKED
    assign load_allowed = control == 0 && clear_left == 0 && owner == NONE && !host_reply;
`endif
    always @(posedge clk) begin
        // 只给管理口加一拍. 先把 DDR 应答锁到 PC 域, 再跟寄存器和启动状态选通.
        // 回包时请求还没撤掉, 这拍不能把同一条命令再发一次.
        host_reply <= owner == HOST && mem_done;
        if (owner == HOST && mem_done)
            host_line <= mem_rdata;
        if (owner == NONE) begin
            if (host_mem && !host_reply) owner <= HOST;
            else if (clear_left != 0) owner <= CLEAR;
            else if (dma_valid) owner <= DMA;
            else if (disk_valid) owner <= DISK;
            else if (cpu_valid) owner <= CPU;
        end else if (mem_done)
            owner <= NONE;

        if (reg_wr && addr == 5 && !running)
            clear_left <= wdata[23:0];
        else if (owner == CLEAR && mem_done)
            clear_left <= clear_left - 1'b1;
    end
    assign mem_valid = owner != NONE;
    assign mem_line = owner == HOST ? addr : owner == DMA ? dma_line : owner == DISK ? disk_line :
                      owner == CLEAR ? clear_left - 1'b1 : cpu_line;
    assign mem_be = owner == HOST ? {16{op == 2}} : owner == DMA ? dma_be :
                    owner == DISK ? disk_be : owner == CLEAR ? 16'hffff : cpu_be;
    assign mem_wdata = owner == HOST ? wdata : owner == DMA ? dma_data :
                       owner == DISK ? disk_data : owner == CLEAR ? 128'd0 : cpu_data;
    assign host_done = !host_mem || host_reply;
    assign dma_done = owner == DMA && mem_done;
    assign disk_done = owner == DISK && mem_done;
    assign cpu_done = owner == CPU && mem_done;
    assign indicators = {disk_status[0], disk_valid, running};

    // 这里读的是锁存值, 调试不会对 PC 端口产生额外的读副作用.
    reg [31:0] last_addr, last_port, last_vga, cycles, mem_count, io_count, vga_count;
    reg [7:0] post, last_irq;
    always @(posedge clk) begin
        if (!rst_n) begin
            last_addr <= 0;
            last_port <= 0;
            last_vga <= 0;
            cycles <= 0;
            mem_count <= 0;
            io_count <= 0;
            vga_count <= 0;
            post <= 0;
            last_irq <= 0;
        end else begin
            if (running) cycles <= cycles + 1'b1;
            if (interrupt_done) last_irq <= interrupt_vector;
            if (wr && port == 16'h80) post <= out_byte;
            if ((av_read || av_write) && !av_wait) begin
                last_addr <= av_addr;
                mem_count <= mem_count + 1'b1;
            end
            if (rd || wr || ide_rd || ide_wr) begin
                last_port <= {wr || ide_wr, 7'd0, out_byte, port};
                io_count <= io_count + 1'b1;
            end
            if (vga_write) begin
                last_vga <= {7'd0, vga_wdata, vga_addr};
                vga_count <= vga_count + 1'b1;
            end
        end
    end
    always @* begin
        if (host_mem)
            host_data = host_line;
        else case (addr)
            0: host_data = {64'd0, SYS_HZ, 16'd0, control};
            1: host_data = trace;
            2: host_data = {post, last_irq, irq, last_vga, last_port, last_addr};
            3: host_data = disk_status;
            4: host_data = {vga_count, io_count, mem_count, cycles};
            5: host_data = {104'd0, clear_left};
            6: host_data = {125'd0, mouse_enabled, mouse_full, key_full};
            7: host_data = {96'd0, console};
            8: host_data = video_status;
            9: host_data = cache_stats;
            10: host_data = usb_stats;
`ifdef PRX_ETHERNET
            11: host_data = net_phy;
            12: host_data = net_stats;
            13: host_data = net_debug;
`endif
`ifdef PRX_PACKED
            14: host_data = pack_info;
            15: host_data = pack_stats;
`endif
            default: host_data = 0;
        endcase
    end
endmodule
