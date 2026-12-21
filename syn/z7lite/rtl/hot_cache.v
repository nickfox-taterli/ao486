// PL 只留读副本, 普通写仍等 PS 确认. PS 负责盯着代码所在的物理地址.
// 切页表, 改代码, DMA 回写都换一轮编号. 用完所有编号先扫干净, 期间直通 PS.
module hot_cache(
    input clk, input rst_n,
    input control, input enable, input purge,
    input [31:0] address, input [3:0] size, input paging, input user_access,
    input fetch, input load, input store, input rmw,
    input take, input fill, input cacheable, input [63:0] answer, input [31:0] payload,
    output can_probe, output hit, output [63:0] cached,
    output reg [31:0] ihits, output reg [31:0] dhits
);
    reg on;
    reg [13:0] generation;
    reg [12:0] clear_index;
    wire flush = purge || control;
    wire sweeping = generation == 0;
    wire active = on && !sweeping && !flush;
    always @(posedge clk) begin
        if(!rst_n) begin
            generation <= 0;
            clear_index <= 0;
            on <= 0;
            ihits <= 0;
            dhits <= 0;
        end else begin
            if(control) on <= enable;
            if(sweeping) begin
                clear_index <= clear_index + 1'b1;
                if(&clear_index) generation <= 1;
            end else if(flush) generation <= generation + 1'b1;
            if(take && hit && fetch) ihits <= ihits + 1'b1;
            if(take && hit && load) dhits <= dhits + 1'b1;
        end
    end

    // 分支目标不一定对齐, 用低三位把它们分散到不同位置.
    wire [12:0] ii = address[15:3] ^ {address[2:0],10'b0};
    wire [34:0] itag = {generation,paging,user_access,address[31:16],address[2:0]};
    (* ram_style="block" *) reg [98:0] ic [0:8191];
    reg [98:0] iq;
    wire [12:0] iw = sweeping ? clear_index : ii;
    always @(posedge clk) begin
        iq <= ic[ii];
        if(sweeping || (active && fill && cacheable && fetch && size == 8))
            ic[iw] <= sweeping ? 99'd0 : {itag,answer};
    end

    // 数据只缓存自然对齐的 1,2,4 字节. 索引用页内偏移, 所有物理别名挤在同一格.
    // 写到相邻两格时, 下一拍再让后一格失效, 不依赖 ARM 识别虚拟地址别名.
    wire [9:0] di = address[11:2];
    wire [39:0] dtag = {generation,paging,user_access,address[31:12],address[1:0],size[1:0]};
    wire basic = size == 1 || (size == 2 && !address[0]) || (size == 4 && address[1:0] == 0);
    wire cross_word = {1'b0,address[1:0]} + size[2:0] > 3'd4;
    reg invalidate;
    reg [9:0] adjacent;
    (* ram_style="block" *) reg [71:0] dc [0:1023];
    reg [71:0] dq;
    wire [9:0] dw = sweeping ? clear_index[9:0] : invalidate ? adjacent : di;
    always @(posedge clk) begin
        invalidate <= active && fill && store && cross_word;
        adjacent <= di + 1'b1;
        dq <= dc[di];
        if(sweeping || invalidate || (active && fill && (store || (load && basic && !rmw))))
            dc[dw] <= (!sweeping && !invalidate && basic && cacheable) ? {dtag,store ? payload : answer[31:0]} : 72'd0;
    end

    assign can_probe = active;
    assign hit = active && ((fetch && size == 8 && iq[98:64] == itag) ||
                            (load && basic && !rmw && dq[71:32] == dtag));
    // AX 寄存器的高位不会写入字节访问. 返回时也按 PS 的约定清掉无效位.
    assign cached = fetch ? iq[63:0] : {32'd0,
                     size == 4 ? dq[31:16] : 16'd0,
                     size != 1 ? dq[15:8] : 8'd0, dq[7:0]};
endmodule
