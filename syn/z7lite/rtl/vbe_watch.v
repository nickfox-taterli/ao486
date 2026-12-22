// HP0 的 64 到 72 MiB 用作可选的线性显存. 只看地址和写应答, 不在 CPU 到 DDR 的路径上加等待.
module vbe_watch(
    input clk, input run, input clear,
    input [62:0] req, input [34:0] rsp,
    output reg dirty
);
    reg pending;
    always @(posedge clk) begin
        if(!run) begin
            pending <= 0;
            dirty <= 0;
        end else begin
            // 每次只有一笔在路上. 收到写应答才通知 ARM, 避免它先读到旧内容.
            if(req[61]) pending <= req[60:57] == 4'h8;
            else if(rsp[33]) pending <= 0;
            if(pending && rsp[33] && !rsp[32] && !rsp[34]) dirty <= 1;
            else if(clear) dirty <= 0;
        end
    end
endmodule
