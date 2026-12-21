`timescale 1ns/1ps
module pc_io_tb;
    reg clk = 0, rst_n = 0;
    always #5 clk = !clk;
    reg [15:0] av_addr;
    reg [3:0] av_be;
    reg [31:0] av_wdata = 32'hddccbbaa;
    reg av_read = 0, av_write = 0;
    wire av_wait, av_rvalid, rd, wr, ide_rd, ide_wr;
    wire [31:0] av_rdata, word_out;
    wire [15:0] port;
    wire [7:0] wdata;
    wire [3:0] mask;
    reg [7:0] rdata;
    reg [31:0] ide_data;
    pc_io dut(.*);
    integer count = 0;
    always @(posedge clk) begin
        if (rd || wr || ide_rd || ide_wr) count <= count + 1;
        if (wr && !((port == 'h3c4 && wdata == 'haa) || (port == 'h3c5 && wdata == 'hbb)))
            $fatal(1, "VGA 地址或数据不对");
        if (ide_wr && (mask !== 3 || word_out[15:0] !== 'hbbaa)) $fatal(1, "IDE 写错");
        rdata <= rd ? port[7:0] : 8'hxx;
        ide_data <= ide_rd ? 32'h44332211 : 32'hxxxxxxxx;
    end

    task access(input [15:0] base, input [3:0] enable, input write);
        begin
            @(negedge clk);
            av_write = write;
            av_read = !write;
            av_addr = base;
            av_be = enable;
            @(posedge clk);
            while (av_wait) @(posedge clk);
            @(negedge clk);
            av_write = 0;
            av_read = 0;
            av_addr = 0;
            if (!write) while (!av_rvalid) @(negedge clk);
        end
    endtask
    initial begin
        #22 rst_n = 1;
        access('h3c4, 3, 1);
        access('h1f0, 3, 1);
        access('h40, 15, 0);
        if (av_rdata !== 32'h43424140) $fatal(1, "字节顺序不对");
        access('h1f0, 15, 0);
        if (av_rdata !== 32'h44332211 || count != 8) $fatal(1, "IDE 拆包了");
        $display("Avalon IO OK");
        $finish;
    end
    initial #2000 $fatal(1, "超时");
endmodule
