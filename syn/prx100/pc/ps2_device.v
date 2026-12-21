// 在 FPGA 里模拟接到 8042 上的键盘或三键鼠标. 外部只要送第二套扫描码或鼠标包.
module ps2_device #(
    parameter MOUSE = 0
) (
    input wire clk, rst_n,
    input wire cmd,
    input wire [7:0] value,
    output wire [7:0] data,
    output wire valid,
    input wire ready,

    input wire push,
    input wire [7:0] event_data,
    output wire almost_full,
    output reg enabled
);
    reg [31:0] reply;
    reg [2:0] count;
    reg [7:0] param_cmd;
    wire empty, full;
    wire [5:0] used;
    wire [7:0] q;
    wire respond = count != 0;
    assign data = respond ? reply[7:0] : q;
    assign valid = respond || (!empty && enabled && !cmd);
    assign almost_full = full || used >= 56;

    simple_fifo #(.width(8), .widthu(6)) events (
        .clk(clk), .rst_n(rst_n), .sclr(cmd && value == 8'hff),
        .wrreq(push), .data(event_data), .rdreq(valid && ready && !respond),
        .q(q), .empty(empty), .full(full), .usedw(used)
    );

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            reply <= 0;
            count <= 0;
            param_cmd <= 0;
            enabled <= !MOUSE;
        end else if (cmd) begin
            // 正常命令先回 FA. 带参数的下一字节也要单独应答.
            reply <= 32'hfa;
            count <= 1;
            param_cmd <= 0;
            if (param_cmd != 0) begin
                if (!MOUSE && param_cmd == 8'hf0 && value == 0) begin
                    reply <= 32'h02fa;
                    count <= 2;
                end
            end else case (value)
                8'hff: begin
                    reply <= 32'h00aafa;
                    count <= MOUSE ? 3 : 2;
                    enabled <= !MOUSE;
                end
                8'hf2: begin
                    reply <= MOUSE ? 32'h00fa : 32'h83abfa;
                    count <= MOUSE ? 2 : 3;
                end
                8'hf4: enabled <= 1;
                8'hf5: enabled <= 0;
                8'hf6: enabled <= !MOUSE;
                8'hf3: param_cmd <= value;
                8'hed, 8'hf0: if (!MOUSE) param_cmd <= value;
                8'he8: if (MOUSE) param_cmd <= value;
                8'hee: if (!MOUSE) reply <= 32'hee;
                8'he9: if (MOUSE) begin
                    reply <= {8'd100, 8'd2, 2'b0, enabled, 5'd0, 8'hfa};
                    count <= 4;
                end
                8'heb: if (MOUSE) begin
                    reply <= 32'h000008fa;
                    count <= 4;
                end
                default: begin end
            endcase
        end else if (respond && ready) begin
            reply <= {8'd0, reply[31:8]};
            count <= count - 1'b1;
        end
    end
endmodule
