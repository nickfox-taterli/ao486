`timescale 1ns/1ps
module autoboot_tb;
    reg clk = 0, calibrated = 0;
    always #5 clk = !clk;
    wire busy;
    wire [7:0] op;
    wire [23:0] addr;
    wire [127:0] wdata;
    reg [127:0] ram [0:262143];
    integer cycles = 0, file, i, clearing = 0;
    wire done = op >= 3 || (op != 0 && cycles % 7 == 0);
    wire [127:0] rdata = op == 3 ? {96'd0, clearing[31:0]} : ram[addr[17:0]];
`ifdef PRX_ETHERNET
    wire [14:0] shared_addr;
    wire [8:0] shared_q;
    prx_packet_ram packets (
        .clk(clk), .boot(busy), .boot_addr(shared_addr), .boot_data(shared_q),
        .isa_addr(14'd0), .dma_addr(14'd0), .isa_wr(1'b0), .dma_wr(1'b0),
        .isa_in(8'd0), .dma_in(8'd0), .frame_addr(14'd0),
        .net_clk(clk), .save(1'b0), .save_addr(14'd0), .save_data(8'd0)
    );
`endif
    autoboot dut (.*);

    initial begin
`ifdef PRX_ETHERNET
        file = $fopen("autoboot-net.bin", "wb");
`else
        file = $fopen("autoboot.bin", "wb");
`endif
        #42 calibrated = 1;
    end
    always @(posedge clk) begin
        cycles <= cycles + 1;
        if (cycles > 5000000) $fatal(1, "解压超时");
        if (clearing > 0) begin
            if (op != 3 || addr != 5) $fatal(1, "没等清零结束");
            clearing <= clearing - 1;
        end
        if (done && (op == 2 || op == 4)) begin
            if (^wdata === 1'bx) $fatal(1, "未初始化数据 %h, 地址 %h", wdata, addr);
            $fwrite(file, "%c%c%c%c", addr[7:0], addr[15:8], addr[23:16], op);
            for (i = 0; i < 16; i = i + 1) $fwrite(file, "%c", wdata[i*8+:8]);
            if (op == 2) ram[addr[17:0]] <= wdata;
            if (op == 4 && addr == 5) clearing <= 55;
        end
        if (!busy) begin
            $fclose(file);
            $display("自启动解压完成, %0d 周期", cycles);
            $finish;
        end
    end
endmodule
