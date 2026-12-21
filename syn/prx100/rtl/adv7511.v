// 直接用 50 MHz 晶振配芯片. SDA 和 SCL 都只拉低, 总线空闲时交给上拉.
module adv7511 (
    input wire clk50,
    inout wire scl,
    inout wire sda,
    output reg ready = 0,
    output reg [4:0] index = 0
);
    // PRX100-D 上 ADV7511 的 7 位地址是 0x39. 用外部同步和 24 位 RGB.
    function [15:0] config_word(input [4:0] n);
        case (n)
            0:  config_word = 16'hd6c0;
            1:  config_word = 16'h4110;
            2:  config_word = 16'h9803;
            3:  config_word = 16'h9a03;
            4:  config_word = 16'h9c30;
            5:  config_word = 16'h9d01;
            6:  config_word = 16'ha2a4;
            7:  config_word = 16'ha3a4;
            8:  config_word = 16'he0d0;
            9:  config_word = 16'hf900;
            10: config_word = 16'h1520;
            11: config_word = 16'h1630;
            default: config_word = 16'haf02;
        endcase
    endfunction

    reg scl_low = 0, sda_low = 0;
    assign scl = scl_low ? 1'b0 : 1'bz;
    assign sda = sda_low ? 1'b0 : 1'bz;
    (* ASYNC_REG = "TRUE" *) reg [1:0] sda_in = 3, scl_in = 3;
    always @(posedge clk50) begin
        sda_in <= {sda_in[0], sda};
        scl_in <= {scl_in[0], scl};
    end

    localparam WAIT_BUS = 0, START = 1, SETUP = 2, RISE = 3, SAMPLE = 4,
               FALL = 5, STOP_LOW = 6, STOP_HIGH = 7, STOP = 8;
    reg [3:0] state = WAIT_BUS;
    reg [22:0] wait_count = 5000000;
    reg [23:0] data;
    reg [3:0] bit_num;
    reg [1:0] byte_num;
    reg nack;

    always @(posedge clk50) begin
        if (wait_count != 0)
            wait_count <= wait_count - 1'b1;
        else if (!ready) begin
            // 一位分成四拍, 每拍 2.5 us.
            wait_count <= 124;
            case (state)
                WAIT_BUS: if (scl_in[1] && sda_in[1]) begin
                    data <= {8'h72, config_word(index)};
                    bit_num <= 0;
                    byte_num <= 0;
                    nack <= 0;
                    sda_low <= 1;
                    state <= START;
                end
                START: begin
                    scl_low <= 1;
                    state <= SETUP;
                end
                SETUP: begin
                    sda_low <= bit_num != 8 && !data[23];
                    state <= RISE;
                end
                RISE: begin
                    scl_low <= 0;
                    state <= SAMPLE;
                end
                SAMPLE: if (scl_in[1]) begin
                    if (bit_num == 8)
                        nack <= sda_in[1];
                    state <= FALL;
                end
                FALL: begin
                    scl_low <= 1;
                    state <= SETUP;
                    if (bit_num != 8) begin
                        bit_num <= bit_num + 1'b1;
                        data <= {data[22:0], 1'b0};
                    end else if (nack || byte_num == 2)
                        state <= STOP_LOW;
                    else begin
                        bit_num <= 0;
                        byte_num <= byte_num + 1'b1;
                    end
                end
                STOP_LOW: begin
                    sda_low <= 1;
                    state <= STOP_HIGH;
                end
                STOP_HIGH: begin
                    scl_low <= 0;
                    state <= STOP;
                end
                STOP: if (scl_in[1]) begin
                    sda_low <= 0;
                    state <= WAIT_BUS;
                    // 没应答就重试这一项, 不能把没插好的屏幕当成配完了.
                    wait_count <= nack ? 499999 : 49999;
                    if (!nack) begin
                        if (index == 12)
                            ready <= 1;
                        else
                            index <= index + 1'b1;
                    end
                end
            endcase
        end
    end
endmodule
