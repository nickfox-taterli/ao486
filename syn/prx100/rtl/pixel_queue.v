// 四个像素凑一包. 两边只传格雷码指针, 出队口多打一拍再去仲裁 DDR.
module pixel_queue (
    input wire clk, push,
    input wire [113:0] data,
    output wire full,
    input wire ui_clk, take,
    output reg valid = 0,
    output reg [113:0] q
);
    // 两块 RAMB36 能存 2048 点. DDR 切行或刷新时, 能暂存两条完整的 VGA 扫描线.
    (* ram_style = "block" *) reg [113:0] fifo [0:511];
    reg [9:0] write_ptr = 0, read_ptr = 0;
    reg [9:0] write_gray = 0, read_gray = 0;
    (* ASYNC_REG = "TRUE" *) reg [9:0] w1 = 0, w2 = 0, r1 = 0, r2 = 0;
    wire [9:0] next_write = write_ptr + 1'b1;
    wire [9:0] next_read = read_ptr + 1'b1;
    assign full = write_gray == {~r2[9:8], r2[7:0]};
    always @(posedge clk) begin
        r1 <= read_gray;
        r2 <= r1;
        if (push && !full) begin
            fifo[write_ptr[8:0]] <= data;
            write_ptr <= next_write;
            write_gray <= next_write ^ (next_write >> 1);
        end
    end
    always @(posedge ui_clk) begin
        w1 <= write_gray;
        w2 <= w1;
        if (!valid || take) begin
            valid <= read_gray != w2;
            if (read_gray != w2) begin
                q <= fifo[read_ptr[8:0]];
                read_ptr <= next_read;
                read_gray <= next_read ^ (next_read >> 1);
            end
        end
    end
endmodule
