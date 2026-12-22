// 读整条 16 字节缓存行. 普通内存写都用 ID 0, 一拍一笔, 允许最多七笔排队等应答.
// 软复位只停 CPU, 这里要把已经发到 PS 的请求收完, 免得堵住 HP0.
module hp_master(
    input clk, input rst_n,
    input [62:0] req, output [35:0] rsp, output busy,
    output reg arvalid, input arready, output [31:0] araddr,
    input rvalid, output rready, input rlast, input [1:0] rresp, input [31:0] rdata,
    output reg awvalid, input awready, output [31:0] awaddr,
    output reg wvalid, input wready, output reg [31:0] wdata, output reg [3:0] wstrb,
    input bvalid, output bready, input [1:0] bresp
);
    reg [24:0] word_addr;
    reg reading;
    reg [2:0] pending;
    wire writing = |pending;
    // 地址和数据可以分开握手. 两边都收下后才复用寄存器. 显存写放在队尾, 收到最后一个 B 才标脏.
    wire extra = writing && !awvalid && !wvalid && !(&pending) && word_addr[24:21]!=4'h8;
    wire take_write = req[61] && (!busy || extra);
    reg [1:0] beat;
    wire read_beat = reading && rvalid;
    wire write_done = writing && bvalid;
    wire last = read_beat && rlast;
    wire fault = (read_beat && (rresp[1] || (rlast != (&beat)))) ||
                 (write_done && bresp[1]);
    assign busy = reading || writing;
    assign rready = reading;
    assign bready = writing;
    // 同拍收完旧写并发出新写时仍报告旧的完成, 缓存优先记住新写.
    assign rsp = {extra, fault, last || (write_done && pending==1), read_beat, rdata};
    // 固定高五位, 只能访问设备树里那块 0x10000000 到 0x17ffffff 的预留区.
    assign araddr = {5'b00010, word_addr[24:2], 4'b0};
    assign awaddr = {5'b00010, word_addr, 2'b0};
    always @(posedge clk) begin
        if(!rst_n) begin
            arvalid <= 0;
            awvalid <= 0;
            wvalid <= 0;
            reading <= 0;
            pending <= 0;
            beat <= 0;
        end else begin
            if(take_write && !write_done) pending <= pending+1'b1;
            if(!take_write && write_done) pending <= pending-1'b1;
            if(!busy || take_write) begin
                arvalid <= req[62];
                reading <= req[62];
                awvalid <= req[61];
                wvalid <= req[61];
                word_addr <= req[60:36];
                wdata <= req[35:4];
                wstrb <= req[3:0];
                beat <= 0;
            end else begin
                if(arready) arvalid <= 0;
                if(awready) awvalid <= 0;
                if(wready) wvalid <= 0;
                if(read_beat) beat <= beat + 1'b1;
                if(last) reading <= 0;
            end
        end
    end
endmodule
