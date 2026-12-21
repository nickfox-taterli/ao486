// 上电先当 8 块 4096 x 9 的 ROM, 让 FreeDOS 用完再给网卡.
// 前 16 KiB 是 8390 的双口包内存, 后 16 KiB 存刚从网线上收到的整帧.
module prx_packet_ram #(
    parameter STARTUP = 1
) (
    input wire clk, boot,
    input wire [14:0] boot_addr,
    output wire [8:0] boot_data,

    input wire [13:0] isa_addr, dma_addr,
    input wire isa_wr, dma_wr,
    input wire [7:0] isa_in, dma_in,
    output wire [7:0] isa_out, dma_out,

    input wire [13:0] frame_addr,
    output wire [7:0] frame_data,
    input wire net_clk, save,
    input wire [13:0] save_addr,
    input wire [7:0] save_data
);
    wire [71:0] a;
    wire [31:0] b;
    reg [2:0] boot_bank;
    reg [1:0] isa_bank, dma_bank, frame_bank;
    always @(posedge clk) begin
        boot_bank <= boot_addr[14:12];
        isa_bank <= isa_addr[13:12];
        dma_bank <= dma_addr[13:12];
        frame_bank <= frame_addr[13:12];
    end
    genvar i;
    generate for (i=0; i<8; i=i+1) begin : banks
        localparam integer DIGIT = 48 + i;
        (* ram_style = "block" *) reg [8:0] mem [0:4095];
        if (STARTUP) begin : init
            initial $readmemh({"boot0", DIGIT[7:0], ".hex"}, mem);
        end
        reg [8:0] qa;
        assign a[i*9+:9] = qa;
        if (i < 4) begin : packets
            wire [11:0] ia = boot ? boot_addr[11:0] : isa_addr[11:0];
            reg [7:0] qb;
            always @(posedge clk) begin
                if (!boot && isa_wr && isa_addr[13:12] == i)
                    mem[ia] <= {1'b0, isa_in};
                qa <= mem[ia];
            end
            always @(posedge clk) begin
                if (!boot && dma_wr && dma_addr[13:12] == i)
                    mem[dma_addr[11:0]] <= {1'b0, dma_in};
                qb <= mem[dma_addr[11:0]][7:0];
            end
            assign b[i*8+:8] = qb;
        end else begin : frames
            always @(posedge clk)
                qa <= mem[boot ? boot_addr[11:0] : frame_addr[11:0]];
            always @(posedge net_clk)
                if (save && save_addr[13:12] == i[1:0])
                    mem[save_addr[11:0]] <= {1'b0, save_data};
        end
    end endgenerate

    assign boot_data = a[boot_bank*9+:9];
    assign isa_out = a[isa_bank*9+:8];
    assign dma_out = b[dma_bank*8+:8];
    assign frame_data = a[36+frame_bank*9+:8];
endmodule
