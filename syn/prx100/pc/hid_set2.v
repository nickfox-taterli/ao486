// HID 键盘每次给的是一张按键表, 8042 要的是按下和松开的边沿.
// 把修饰键放到 120..127. 先松普通键再松修饰键, 新按键按相反的顺序送.
module hid_set2 (
    input wire clk, rst_n,
    input wire [63:0] keys,
    input wire [23:0] mouse,
    input wire keys_valid, mouse_valid,
    input wire key_full, mouse_full, mouse_enabled,
    input wire host_key, host_mouse,
    input wire [7:0] host_byte,
    output wire key_push, mouse_push,
    output wire [7:0] key_data, mouse_data
);
    // 最高位为 1 时先送 E0. 键值按 USB HID 键盘用法编号排列.
    function [8:0] set2(input [6:0] key);
        case (key)
            // A 到 Z
            7'd4: set2 = 9'h01c;
            7'd5: set2 = 9'h032;
            7'd6: set2 = 9'h021;
            7'd7: set2 = 9'h023;
            7'd8: set2 = 9'h024;
            7'd9: set2 = 9'h02b;
            7'd10: set2 = 9'h034;
            7'd11: set2 = 9'h033;
            7'd12: set2 = 9'h043;
            7'd13: set2 = 9'h03b;
            7'd14: set2 = 9'h042;
            7'd15: set2 = 9'h04b;
            7'd16: set2 = 9'h03a;
            7'd17: set2 = 9'h031;
            7'd18: set2 = 9'h044;
            7'd19: set2 = 9'h04d;
            7'd20: set2 = 9'h015;
            7'd21: set2 = 9'h02d;
            7'd22: set2 = 9'h01b;
            7'd23: set2 = 9'h02c;
            7'd24: set2 = 9'h03c;
            7'd25: set2 = 9'h02a;
            7'd26: set2 = 9'h01d;
            7'd27: set2 = 9'h022;
            7'd28: set2 = 9'h035;
            7'd29: set2 = 9'h01a;
            // 数字行
            7'd30: set2 = 9'h016;
            7'd31: set2 = 9'h01e;
            7'd32: set2 = 9'h026;
            7'd33: set2 = 9'h025;
            7'd34: set2 = 9'h02e;
            7'd35: set2 = 9'h036;
            7'd36: set2 = 9'h03d;
            7'd37: set2 = 9'h03e;
            7'd38: set2 = 9'h046;
            7'd39: set2 = 9'h045;
            // 回车, 退出, 退格, 制表, 空格, 标点和大写锁定
            7'd40: set2 = 9'h05a;
            7'd41: set2 = 9'h076;
            7'd42: set2 = 9'h066;
            7'd43: set2 = 9'h00d;
            7'd44: set2 = 9'h029;
            7'd45: set2 = 9'h04e;
            7'd46: set2 = 9'h055;
            7'd47: set2 = 9'h054;
            7'd48: set2 = 9'h05b;
            7'd49: set2 = 9'h05d;
            7'd50: set2 = 9'h05d;
            7'd51: set2 = 9'h04c;
            7'd52: set2 = 9'h052;
            7'd53: set2 = 9'h00e;
            7'd54: set2 = 9'h041;
            7'd55: set2 = 9'h049;
            7'd56: set2 = 9'h04a;
            7'd57: set2 = 9'h058;
            // F1 到 F12
            7'd58: set2 = 9'h005;
            7'd59: set2 = 9'h006;
            7'd60: set2 = 9'h004;
            7'd61: set2 = 9'h00c;
            7'd62: set2 = 9'h003;
            7'd63: set2 = 9'h00b;
            7'd64: set2 = 9'h083;
            7'd65: set2 = 9'h00a;
            7'd66: set2 = 9'h001;
            7'd67: set2 = 9'h009;
            7'd68: set2 = 9'h078;
            7'd69: set2 = 9'h007;
            // 滚动锁定
            7'd71: set2 = 9'h07e;
            // 编辑区和方向键
            7'd73: set2 = 9'h170;
            7'd74: set2 = 9'h16c;
            7'd75: set2 = 9'h17d;
            7'd76: set2 = 9'h171;
            7'd77: set2 = 9'h169;
            7'd78: set2 = 9'h17a;
            7'd79: set2 = 9'h174;
            7'd80: set2 = 9'h16b;
            7'd81: set2 = 9'h172;
            7'd82: set2 = 9'h175;
            // 小键盘, 欧式反斜线和菜单键
            7'd83: set2 = 9'h077;
            7'd84: set2 = 9'h14a;
            7'd85: set2 = 9'h07c;
            7'd86: set2 = 9'h07b;
            7'd87: set2 = 9'h079;
            7'd88: set2 = 9'h15a;
            7'd89: set2 = 9'h069;
            7'd90: set2 = 9'h072;
            7'd91: set2 = 9'h07a;
            7'd92: set2 = 9'h06b;
            7'd93: set2 = 9'h073;
            7'd94: set2 = 9'h074;
            7'd95: set2 = 9'h06c;
            7'd96: set2 = 9'h075;
            7'd97: set2 = 9'h07d;
            7'd98: set2 = 9'h070;
            7'd99: set2 = 9'h071;
            7'd100: set2 = 9'h061;
            7'd101: set2 = 9'h12f;
            // 左 Ctrl, Shift, Alt, Win 和它们的右侧版本
            7'd120: set2 = 9'h014;
            7'd121: set2 = 9'h012;
            7'd122: set2 = 9'h011;
            7'd123: set2 = 9'h11f;
            7'd124: set2 = 9'h114;
            7'd125: set2 = 9'h059;
            7'd126: set2 = 9'h111;
            7'd127: set2 = 9'h127;
            default: set2 = 0;
        endcase
    endfunction

    reg [127:0] pressed;
    reg [63:0] report;
    reg [7:0] phase;
    reg scanning, pending;
    wire [6:0] id = phase[7] ? ~phase[6:0] : phase[6:0];
    wire [8:0] code = set2(id);
    wire down = id >= 120 ? report[{3'b0, id[2:0]}] :
                (report[23:16] == {1'b0, id} || report[31:24] == {1'b0, id} ||
                 report[39:32] == {1'b0, id} || report[47:40] == {1'b0, id} ||
                 report[55:48] == {1'b0, id} || report[63:56] == {1'b0, id});
    wire change = code != 0 && down != pressed[id] && down == phase[7];

    // USB 的 E0, F0 前缀和后面的码连续送完. 如果这几拍 JTAG 也来一个字节, 先帮它存着.
    // JTAG 一次传输要 160 多个 TCK, 比送完三字节长得多.
    reg [23:0] key_bits, mouse_bits;
    reg [1:0] key_left, mouse_left, mouse_pos;
    reg key_cont, key_waiting, mouse_waiting;
    reg [7:0] held_key, held_mouse;
    wire key_host_out = key_waiting && key_left == 0;
    wire mouse_host_out = mouse_waiting && mouse_left == 0;
    assign key_push = key_left != 0 || key_waiting;
    assign key_data = key_left != 0 ? key_bits[7:0] : held_key;
    assign mouse_push = mouse_left != 0 || mouse_waiting;
    assign mouse_data = mouse_left != 0 ? mouse_bits[7:0] : held_mouse;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            key_waiting <= 0;
            mouse_waiting <= 0;
            key_cont <= 0;
            mouse_pos <= 0;
        end else begin
            if (host_key) held_key <= host_byte;
            if (host_mouse) held_mouse <= host_byte;
            key_waiting <= host_key || (key_waiting && !key_host_out);
            mouse_waiting <= host_mouse || (mouse_waiting && !mouse_host_out);
            if (key_host_out) key_cont <= held_key == 8'he0 || held_key == 8'hf0;
            if (mouse_host_out) mouse_pos <= mouse_pos == 2 ? 0 : mouse_pos + 1'b1;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pressed <= 0;
            phase <= 0;
            scanning <= 0;
            pending <= 0;
            key_left <= 0;
        end else begin
            // 键盘报错时先保持现状, 等下一份完整报告再算变化.
            if (keys_valid && (keys[23:16] == 0 || keys[23:16] > 3)) begin
                report <= keys;
                pending <= 1;
            end else if (!scanning && pending) begin
                phase <= 0;
                pending <= 0;
                scanning <= 1;
            end
            if (key_left != 0) begin
                key_bits <= {8'd0, key_bits[23:8]};
                key_left <= key_left - 1'b1;
            end else if (scanning && (!change || (!key_full && !key_cont && !host_key && !key_waiting))) begin
                phase <= phase + 1'b1;
                if (phase == 255) scanning <= 0;
                if (change) begin
                    pressed[id] <= down;
                    if (!down && code[8]) begin
                        key_bits <= {code[7:0], 16'hf0e0};
                        key_left <= 3;
                    end else if (!down || code[8]) begin
                        key_bits <= {8'd0, code[7:0], down ? 8'he0 : 8'hf0};
                        key_left <= 2;
                    end else begin
                        key_bits <= {16'd0, code[7:0]};
                        key_left <= 1;
                    end
                end
            end
        end
    end

    // HID 向下为正, PS/2 向上为正. 用九位做取反, 这样 -128 也能表达.
    reg mouse_pending;
    reg [23:0] sample;
    wire [8:0] dy = 9'd0 - {sample[23], sample[23:16]};
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            mouse_left <= 0;
            mouse_pending <= 0;
        end else begin
            if (mouse_valid) begin
                sample <= mouse;
                mouse_pending <= mouse_enabled;
            end
            if (mouse_left != 0) begin
                mouse_bits <= {8'd0, mouse_bits[23:8]};
                mouse_left <= mouse_left - 1'b1;
            end else if (mouse_pending && !mouse_full && mouse_pos == 0 && !host_mouse && !mouse_waiting) begin
                mouse_bits <= {dy[7:0], sample[15:8], 2'b00, dy[8], sample[15], 1'b1, sample[2:0]};
                mouse_left <= 3;
                if (!mouse_valid) mouse_pending <= 0;
            end
        end
    end
endmodule
