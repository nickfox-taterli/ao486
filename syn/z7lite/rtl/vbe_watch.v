// 只看 HP0 的写地址和应答. 把 8 MiB 线性显存按 128 KiB 分段, 让 ARM 少读没动过的行.
module vbe_watch(
    input clk, input run, input clear,
    input [62:0] req, input [34:0] rsp,
    output reg dirty, output reg saved, output reg [5:0] first, last
);
    reg pending;
    reg [5:0] block, low, high;
    wire written = pending && rsp[33] && !rsp[32] && !rsp[34];
    always @(posedge clk) begin
        if(!run) begin
            pending <= 0;
            dirty <= 0;
            saved <= 0;
            first <= 0;
            last <= 0;
            low <= 0;
            high <= 0;
        end else begin
            // 显存写一定是队尾. 等队尾应答成功之后, ARM 才能看见这次写.
            if(req[61]) begin
                pending <= req[60:57] == 4'h8;
                block <= req[56:51];
            end else if(rsp[33]) pending <= 0;
            // 读到脏标志和真正清掉它之间可能还有写入. 清除那拍才锁定范围, 同拍新写归下一帧.
            if(clear) begin
                saved <= dirty;
                first <= low;
                last <= high;
            end
            if(written) begin
                dirty <= 1;
                if(!dirty || clear || block<low) low <= block;
                if(!dirty || clear || block>high) high <= block;
            end else if(clear) dirty <= 0;
        end
    end
endmodule
