// 保留原 IDE, 软驱和 8237. 三者在 PC 时钟域工作, 只有整行读写才过 DDR 桥.
module storage #(
    parameter integer LINE_BITS = 24
) (
    input wire clk, rst_n,
    input wire [15:0] port,
    input wire rd, wr,
    input wire [7:0] wdata,
    output wire [7:0] rdata,
    input wire ide_rd, ide_wr,
    input wire [3:0] mask,
    input wire [31:0] word_out,
    output wire [31:0] ide_data,
    output wire irq6, irq14,

    input wire [11:0] mgmt_addr,
    input wire [31:0] mgmt_data,
    input wire mgmt_wr,
    input wire remote_disk, host_ack,
    output wire [127:0] status,

    output wire valid,
    output wire [LINE_BITS-1:0] line,
    output wire [15:0] be,
    output wire [127:0] data,
    input wire done,
    input wire [127:0] ram_data,

    output wire dma_valid,
    output wire [23:0] dma_line,
    output wire [15:0] dma_be,
    output wire [127:0] dma_data,
    input wire dma_done
);
    wire [31:0] hd_addr, fd_addr, hd_param, fd_param, to_fifo, from_hd;
    wire [7:0] from_fd;
    wire hd_lock, fd_lock, hd_wait, fd_wait, hd_grant, fd_grant, hd_wr, fd_wr;
    wire hd_rd_fifo, fd_rd_fifo, hd_wr_fifo, fd_wr_fifo;
    wire alt_rd, alt_wr;
    wire [7:0] alt_rdata, alt_wdata;

    hdd ide (
        .clk(clk), .rst_n(rst_n), .irq(irq14),
        .io_address(port[2]), .io_byteenable(mask),
        .io_read(ide_rd), .io_write(ide_wr), .io_writedata(word_out), .io_readdata(ide_data),
        .ide_3f6_read(alt_rd), .ide_3f6_write(alt_wr),
        .ide_3f6_writedata(alt_wdata), .ide_3f6_readdata(alt_rdata),
        .sd_master_address(hd_addr), .sd_master_waitrequest(hd_wait),
        .sd_master_read(hd_lock), .sd_master_readdatavalid(hd_grant), .sd_master_readdata(32'd2),
        .sd_master_write(hd_wr), .sd_master_writedata(hd_param),
        .sd_slave_address(9'd0), .sd_slave_read(hd_rd_fifo), .sd_slave_write(hd_wr_fifo),
        .sd_slave_readdata(from_hd), .sd_slave_writedata(to_fifo),
        .mgmt_address(mgmt_addr[2:0]), .mgmt_writedata(mgmt_data),
        .mgmt_write(mgmt_wr && mgmt_addr[11:8] == 3)
    );

    wire dma_req, dma_ack, dma_terminal;
    wire [7:0] dma_to_fd, fd_to_dma, fd_rdata;
    wire fdc = port[15:3] == 13'h07e;
    floppy fd (
        .clk(clk), .rst_n(rst_n), .irq(irq6),
        .dma_floppy_req(dma_req), .dma_floppy_ack(dma_ack), .dma_floppy_terminal(dma_terminal),
        .dma_floppy_readdata(dma_to_fd), .dma_floppy_writedata(fd_to_dma),
        .io_address(port[2:0]), .io_read(rd && fdc), .io_write(wr && fdc),
        .io_writedata(wdata), .io_readdata(fd_rdata),
        .ide_3f6_read(alt_rd), .ide_3f6_write(alt_wr),
        .ide_3f6_writedata(alt_wdata), .ide_3f6_readdata(alt_rdata),
        .sd_master_address(fd_addr), .sd_master_waitrequest(fd_wait),
        .sd_master_read(fd_lock), .sd_master_readdatavalid(fd_grant), .sd_master_readdata(32'd1),
        .sd_master_write(fd_wr), .sd_master_writedata(fd_param),
        .sd_slave_address(9'd0), .sd_slave_read(fd_rd_fifo), .sd_slave_write(fd_wr_fifo),
        .sd_slave_readdata(from_fd), .sd_slave_writedata(to_fifo[7:0]),
        .mgmt_address(mgmt_addr[3:0]), .mgmt_writedata(mgmt_data),
        .mgmt_write(mgmt_wr && mgmt_addr[11:8] == 2)
    );

    disk_engine #(.LINE_BITS(LINE_BITS)) backend (
        .clk(clk), .rst_n(rst_n), .remote_disk(remote_disk), .host_ack(host_ack), .status(status),
        .hd_lock(hd_lock), .fd_lock(fd_lock), .hd_wait(hd_wait), .fd_wait(fd_wait),
        .hd_grant(hd_grant), .fd_grant(fd_grant), .hd_wr(hd_wr), .fd_wr(fd_wr),
        .hd_reg(hd_addr[3:2]), .fd_reg(fd_addr[3:2]), .hd_param(hd_param), .fd_param(fd_param),
        .hd_rd_fifo(hd_rd_fifo), .fd_rd_fifo(fd_rd_fifo),
        .hd_wr_fifo(hd_wr_fifo), .fd_wr_fifo(fd_wr_fifo),
        .to_fifo(to_fifo), .from_hd(from_hd), .from_fd(from_fd),
        .valid(valid), .line(line), .be(be), .wdata(data), .done(done), .rdata(ram_data)
    );

    wire slave = port[15:4] == 0;
    wire page = port[15:4] == 12'h008;
    wire master = port[15:5] == 11'h006;
    wire [7:0] slave_q, page_q, master_q;
    assign rdata = slave ? slave_q : page ? page_q : master ? master_q :
                   port == 16'h3f6 ? alt_rdata : fdc ? fd_rdata : 8'hff;

    wire [31:0] dma_addr;
    wire [7:0] dma_wdata;
    wire dma_read, dma_write;
    reg dma_rvalid;
    reg [7:0] dma_rdata;
    // 8237 只有 24 位地址, 丢掉原 Qsys 加在高位的 SDRAM 基址.
    assign dma_valid = dma_read || dma_write;
    assign dma_line = {4'd0, dma_addr[23:4]};
    assign dma_be = dma_write ? 16'b1 << dma_addr[3:0] : 16'b0;
    assign dma_data = {16{dma_wdata}};
    always @(posedge clk) begin
        dma_rvalid <= dma_read && dma_done;
        if (dma_done)
            dma_rdata <= ram_data[dma_addr[3:0]*8 +: 8];
    end

    pc_dma dma (
        .clk(clk), .rst_n(rst_n),
        .slave_address(port[3:0]), .slave_read(rd && slave), .slave_write(wr && slave),
        .slave_writedata(wdata), .slave_readdata(slave_q),
        .page_address(port[3:0]), .page_read(rd && page), .page_write(wr && page),
        .page_writedata(wdata), .page_readdata(page_q),
        .master_address(port[4:0]), .master_read(rd && master), .master_write(wr && master),
        .master_writedata(wdata), .master_readdata(master_q),
        .avm_address(dma_addr), .avm_waitrequest(!dma_done),
        .avm_read(dma_read), .avm_readdatavalid(dma_rvalid), .avm_readdata(dma_rdata),
        .avm_write(dma_write), .avm_writedata(dma_wdata),
        .dma_floppy_req(dma_req), .dma_floppy_ack(dma_ack), .dma_floppy_terminal(dma_terminal),
        .dma_floppy_readdata(dma_to_fd), .dma_floppy_writedata(fd_to_dma),
        .dma_soundblaster_req(1'b0), .dma_soundblaster_ack(), .dma_soundblaster_terminal(),
        .dma_soundblaster_readdata(), .dma_soundblaster_writedata(8'd0)
    );
endmodule
