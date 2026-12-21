// 用 MDC 逐位检查探针. 同时改动下一档, 当前的三条写命令也得干净地发完.
module mdio_rate_tb;
    reg clk = 0;
    always #11 clk = ~clk;
    reg [1:0] rate = 2;
    tri1 mdio;
    wire rst_n, mdc, present;
    wire [31:0] id;
    wire [15:0] status;
    prx_mdio dut(clk, rate, rst_n, mdc, mdio, id, status, present);

    reg drive = 0, next_value = 1;
    assign mdio = drive ? next_value : 1'bz;
    integer pos = 0, writes = 0;
    reg [63:0] bits;
    reg [15:0] data, want;
    reg read;
    always @(posedge mdc) begin
        bits = {bits[62:0],mdio};
        if (pos == 45) begin
            if (bits[45:14] !== 32'hffffffff || bits[9:5] !== 5'd1) $fatal(1,"地址或前导码错");
            read = bits[13:10] == 4'b0110;
            if (read) case (bits[4:0])
                2: data = 16'h001c;
                3: data = 16'hc915;
                17: data = 16'h6c02;
                default: $fatal(1,"读地址错");
            endcase
        end
        if (pos == 63 && !read) begin
            if (!present || id !== 32'h001cc915 || bits[31:28] !== 4'b0101 || bits[17:16] !== 2'b10)
                $fatal(1,"写命令错");
            case (writes%3)
                0: begin
                    if (bits[22:18] !== 5'd9) $fatal(1,"先设置千兆能力");
                    want = writes<6 ? 0 : 16'h0200;
                end
                1: begin
                    if (bits[22:18] !== 5'd4) $fatal(1,"再设置十兆和百兆能力");
                    case (writes)
                        1: want = 16'h0101;
                        4: want = 16'h0041;
                        7: want = 16'h0001;
                        default: want = 16'h0141;
                    endcase
                end
                2: begin
                    if (bits[22:18] !== 5'd0) $fatal(1,"最后再重新协商");
                    want = 16'h1200;
                end
            endcase
            if (bits[15:0] !== want) $fatal(1,"实收 %h, 预期 %h",bits[15:0],want);
            writes = writes+1;
        end
        #50;
        drive = read && pos>=46 && pos<63;
        next_value = pos==46 ? 0 : data[62-pos];
        pos = (pos+1)%64;
    end
    initial begin
        #10 dut.power = 21'h0ffffc;
        wait (writes==1);
        rate = 1;
        wait (writes==6);
        rate = 3;
        wait (writes==9);
        rate = 0;
        wait (writes==12);
        repeat (260) @(posedge mdc);
        if (writes!=12 || !present || status!==16'h6c02) $fatal(1,"没有回到轮询");
        $display("四种自协商设置和读回通过");
        $finish;
    end
    initial #36000000 $fatal(1,"等不到 MDIO");
endmodule
