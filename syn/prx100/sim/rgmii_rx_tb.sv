// 按 IDDR 给出的两个沿来喂数据. 十兆多半拍前导码时, D5 后的每个字节都得对上.
module rgmii_rx_tb;
    reg clk = 0, slow = 1;
    reg [4:0] rise = 0, fall = 0;
    wire [7:0] octet;
    wire step, valid, error;
    always #4 clk = ~clk;
    prx_rx_octet dut(clk, slow, rise, fall, octet, step, valid, error);

    task pair;
        input [4:0] a,b;
        input enable;
        input [7:0] data;
        input bad;
        begin
            @(negedge clk);
            rise = a;
            fall = b;
            #1;
            if (valid !== a[4] || step !== enable || (step && error !== bad) ||
                (step && valid && octet !== data))
                $fatal(1, "rise=%h fall=%h enable=%b value=%h error=%b",a,b,step,octet,error);
        end
    endtask
    task send;
        input [7:0] data;
        input [1:0] errors;
        begin
            pair({1'b1,data[3:0]},{!errors[0],data[3:0]},0,0,0);
            pair({1'b1,data[7:4]},{!errors[1],data[7:4]},1,data,|errors);
        end
    endtask
    integer count, j;
    initial begin
        for (count=11;count<=22;count=count+1) begin
            pair(0,0,1,0,0);
            for (j=0;j<count;j=j+1)
                pair(5'h15,5'h15,j[0],8'h55,0);
            pair(5'h1d,5'h1d,1,8'hd5,0);
            send(8'h55,0);
            send(8'h5d,0);
            send(8'hd5,0);
            for (j=0;j<256;j=j+1) send(j,0);
            send(8'he0,1);
            send(8'h35,2);
            send(8'h0e,3);
            pair(0,0,1,0,0);
        end
        // 最后一对只剩半个字节也算错. 千兆不拼半字节, 每拍都要送.
        pair(5'h15,5'h15,0,0,0);
        pair(0,0,1,0,1);
        pair(0,0,1,0,0);
        slow = 0;
        for (j=0;j<256;j=j+1)
            pair({1'b1,j[3:0]}, {1'b1,j[7:4]},1,j,0);
        pair(5'h15,5'h0d,1,8'hd5,1);
        pair(0,0,1,0,0);
        $display("十兆, 百兆, 千兆接收对齐和错误位检查通过");
        $finish;
    end
endmodule
