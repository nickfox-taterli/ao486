// PS 填页表缓存, PL 命中后自己走 HP0. 指令和数据按物理地址共用缓存.
// 写完缓存就能继续从缓存读. 再读 DDR 或访问 PS 之前必须收完写应答.
module hp_cache(
    input clk, input rst_n,
    input [2:0] op, input [3:0] size, input [31:0] address, payload,
    input [8:0] early_index, early_offset, input early_data,
    input paging, user_access, writable, wp, align_check,
    input purge, killed, host_finish,
    input host_wr_en, input [3:0] host_wr_reg, input [31:0] host_wr_data,
    output visible, output mapping, output reg fault,
    output done, output [3:0] length, output [63:0] answer,
    output [62:0] ddr_req, input [35:0] ddr_rsp,
    output reg [31:0] ihits, dhits, ifills, dfills, stores
);
    localparam FETCH=3'd1, LOAD=3'd2, STORE=3'd3;
    localparam IDLE=3'd0, XLAT=3'd1, ASK=3'd2, TAG=3'd3, READ=3'd4,
               PAIR=3'd5, COMPLETE=3'd6, PASS=3'd7;
    reg [2:0] state;
    reg enabled, draining, second;
    wire control = host_wr_en && host_wr_reg==7;
    wire mapped = host_wr_en && host_wr_reg==8 && mapping;
    wire invalidate = host_wr_en && host_wr_reg==9;
    wire fetch = op==FETCH;
    wire store = op==STORE;
    wire [3:0] left = store ? 4'd4 - {2'd0,address[1:0]} : 4'd8 - {1'b0,address[2:0]};
    wire unaligned = (size==2 && address[0]) || (size==4 && |address[1:0]);
    // 常见的 16 位和 32 位访问只要还在同一行就能拆开做. 跨行和可能触发 #AC 的仍交给 PS.
    wire fits = (size==2 && !(&address[3:0])) || (size==4 && !(&address[3:2]));
    wire split = !fetch && size>left && fits;
    wire eligible = fetch || ((op==LOAD || store) && (size<=left || fits) &&
                                !(user_access && align_check && unaligned));
    assign length = fetch && size>left ? left : size;
    assign visible = !draining && (state==ASK || state==PASS);
    assign mapping = !draining && state==ASK;

    // 页号一共 15 位. 标记里区分 CPL, PG, WP 和读写, 不把一次读当作写授权.
    reg [19:0] tepoch;
    reg [15:0] depoch;
    reg clearing;
    reg [12:0] index;
    wire reset_tlb = control || purge;
    always @(posedge clk) begin
        if(!rst_n) enabled <= 0;
        else if(control) enabled <= host_wr_data[0];
        if(!rst_n || (reset_tlb && (&tepoch)) || (control && (&depoch))) begin
            index <= 0;
            clearing <= 1;
            tepoch <= 1;
            depoch <= 1;
        end else if(clearing) begin
            index <= index + 1'b1;
            if(&index) clearing <= 0;
        end else begin
            if(reset_tlb) tepoch <= tepoch + 1'b1;
            if(control) depoch <= depoch + 1'b1;
        end
    end
    wire [8:0] ti = address[20:12];
    wire [33:0] key = {tepoch,paging,user_access,wp,address[31:21]};
    (* ram_style="block" *) reg [49:0] tlb [0:511];
    reg [49:0] tq;
    reg [8:0] early_q;
    reg early_valid;
    reg put_page;
    reg [8:0] page_slot;
    reg [49:0] page_value;
    // 流水线会异步复位. 先把取消信号采到寄存器里, 再让它影响 BRAM 的写使能.
    // 本次访问直接用 PS 的回包, 下一笔读到页号前这里已经写完了.
    always @(posedge clk) begin
        // 总线空闲时先读下一笔可能用到的表项. 写表同拍的读数不用, 包括清表和映射替换.
        tq <= tlb[op==0 ? early_index : ti];
        early_q <= early_index;
        early_valid <= rst_n && op==0 && !clearing && !put_page;
        put_page <= rst_n && (clearing || (mapped && !killed && !reset_tlb));
        page_slot <= clearing ? index[8:0] : ti;
        page_value <= clearing ? 50'd0 : {key,writable,host_wr_data[14:0]};
        if(put_page) tlb[page_slot] <= page_value;
    end
    wire tlb_match = !clearing && !reset_tlb && tq[49:16]==key && (!writable || tq[15]);
    // 仍用锁存后的地址和本次访问权限作判断. 只要有一项没对上就照原来再读一次.
    wire early_hit = early_valid && early_q==ti && tlb_match;
    wire [14:0] next_ppn = mapped ? host_wr_data[14:0] : tq[14:0];
    reg [14:0] ppn;
    wire [1:0] slot = address[3:2] + {1'd0,second};
    wire [24:0] word_addr = {ppn,address[11:4],slot};

    // 代码和数据各记住最近一页. 空闲时按低五位读一行, 真正的页号, 权限和偏移全对上才收.
    reg [4:0] code_hint, data_hint, hint_q;
    wire [4:0] hint = early_data ? data_hint : code_hint;
    reg [8:0] offset_q;
    reg clean, posted;
    reg [9:0] cache_addr;
    always @(posedge clk) begin
        if(!rst_n) begin
            code_hint <= 0;
            data_hint <= 0;
        end else if(state==TAG) begin
            if(fetch) code_hint <= ppn[4:0];
            if(op==LOAD) data_hint <= ppn[4:0];
        end
        hint_q <= hint;
        offset_q <= early_offset;
        // 提前写交给 HP0 后, 下一拍才改 BRAM. 同时预读同一双字时必须重读.
        clean <= !invalidate && (!posted || early_offset!=cache_addr[9:1]);
    end

    // 每行 4 个双字. 虚拟地址只提供页内偏移, 比较和替换都用同一个物理行号.
    wire upper = address[3] || (split && (state==TAG || state==COMPLETE));
    // PS 刚填的页号在 TAG 时还没从页表读回来. 补读和第二次写沿用刚锁存的页号.
    wire [4:0] row = state==TAG || state==COMPLETE ? ppn[4:0] : next_ppn[4:0];
    wire [13:0] ri = op==0 ? {hint,early_offset} : {row,address[11:4],upper};
    wire [12:0] line = word_addr[14:2];
    wire [25:0] tag = {depoch,ppn[14:5]};
    (* ram_style="block" *) reg [25:0] tags [0:8191];
    reg [25:0] tag_q;
    wire hit = tag_q==tag && !clearing;
    // 数据需要拼两半时仍去 TAG, 没对齐且要报 #AC 时直接转 PS.
    wire fast_read = state==IDLE && enabled && early_hit && clean && !invalidate &&
                     (fetch || (op==LOAD && eligible && !split)) &&
                     offset_q==address[11:3] && hint_q==tq[4:0] && tag_q=={depoch,tq[14:5]};
    wire fill = state==READ && ddr_rsp[32];
    wire last = ddr_rsp[33];
    wire [12:0] tag_w = clearing ? index : invalidate ? host_wr_data[16:4] : line;
    always @(posedge clk) begin
        tag_q <= tags[ri[13:1]];
        if(clearing || invalidate || (fill && last))
            tags[tag_w] <= clearing || invalidate ? 26'd0 : tag;
    end

    // 把溢出的字节绕回低位. 两次写都用同一份数据, 只换地址和字节使能.
    wire [63:0] rotated = {payload,payload} >> {2'd0-address[1:0],3'd0};
    wire [31:0] data = rotated[31:0];
    wire [7:0] masks = (size==1 ? 8'h1 : size==2 ? 8'h3 : 8'hf) << address[1:0];
    wire [3:0] mask = second ? masks[7:4] : masks[3:0];
    wire issue_read = state==TAG && !draining && !store && !hit;
    wire can_write = !draining || ddr_rsp[35];
    // 权限齐了, 一个双字装得下, 就能直接排进写队列. 缓存要等本拍读出的物理标记.
    wire fast_store = state==IDLE && enabled && early_hit && store && eligible && !split && can_write;
    wire slow_store = state==TAG && can_write && store;
    wire issue_write = fast_store || slow_store;
    wire [14:0] issue_page = state==IDLE ? tq[14:0] : ppn;
    reg [31:0] cache_data;
    reg [7:0] cache_mask;
    always @(posedge clk) begin
        posted <= rst_n && fast_store;
        cache_addr <= address[11:2];
        cache_data <= data;
        cache_mask <= masks;
    end
    // 主控有一套地址和数据寄存器, 发出一笔后可以等 B 通道慢慢回.
    // 这期间放行命中读和主控能接下的写. 向 PS 申请页号得等, 因为可能刚写了页表.
    always @(posedge clk) begin
        if(!rst_n || host_finish || done) second <= 0;
        else if(issue_write) second <= 1;
        if(!rst_n) draining <= 0;
        else if(issue_write) draining <= 1;
        else if(last) draining <= 0;
    end
    assign ddr_req = {issue_read,issue_write,issue_page,word_addr[9:0],data,mask};
    reg [1:0] beat;
    reg [63:0] saved;
    // 两个相邻的双字放在同一个地址. 取指一次能读出 8 字节, HP0 仍按 4 字节填充.
    // 快写之后 CPU 可以立刻换地址和数据. 普通写也用这组寄存器, 拆成两笔时只切换字节使能.
    wire [1:0] cache_slot = cache_addr[1:0] + {1'b0,second};
    wire [13:0] di = {ppn[4:0],cache_addr[9:2],fill ? beat[1] : cache_slot[1]};
    wire [31:0] updated = fill ? ddr_rsp[31:0] : cache_data;
    wire [3:0] strobes = second ? cache_mask[7:4] : cache_mask[3:0];
    wire [3:0] lanes = fill ? 4'hf : ((posted || slow_store) && hit) ? strobes : 4'd0;
    wire [7:0] enables = (fill ? beat[0] : cache_slot[0]) ? {lanes,4'd0} : {4'd0,lanes};
    (* ram_style="block" *) reg [63:0] words [0:16383];
    reg [63:0] word_q;
    integer i;
    always @(posedge clk) begin
        word_q <= words[ri];
        for(i=0;i<8;i=i+1) begin
            if(enables[i]) words[di][i*8+:8] <= updated[(i%4)*8+:8];
        end
        // 跨 8 字节边界时先记住前半行的末 4 字节, 下一拍拼上后半行开头.
        if(state==TAG && split && hit && !store) saved[63:32] <= word_q[63:32];
        if(fill && beat[1]==word_addr[1]) begin
            if(beat[0]) saved[63:32] <= ddr_rsp[31:0];
            else saved[31:0] <= ddr_rsp[31:0];
        end
    end
    wire [63:0] source = state==PAIR ? {word_q[31:0],saved[63:32]} :
                         state==COMPLETE ? saved : word_q;
    wire [63:0] shifted = source >> {address[2] && state!=PAIR,address[1:0],3'd0};
    genvar j;
    generate for(j=0;j<8;j=j+1) begin: bytes
        assign answer[j*8+:8] = length>j ? shifted[j*8+:8] : 8'd0;
    end endgenerate
    assign done = fast_read || (((state==TAG && hit && !store) || state==COMPLETE) && !split) ||
                  state==PAIR || (issue_write && (!split || second)) || (mapped && killed);

    always @(posedge clk) begin
        if(!rst_n) begin
            state <= IDLE;
            fault <= 0;
            ihits <= 0;
            dhits <= 0;
            ifills <= 0;
            dfills <= 0;
            stores <= 0;
        end else begin
            if(ddr_rsp[34]) fault <= 1;
            if(host_finish || done) state <= IDLE;
            else case(state)
                IDLE: if(op!=0) begin
                    if(!enabled || !eligible) state <= PASS;
                    else if(!clearing) state <= early_hit ? TAG : XLAT;
                end
                XLAT: state <= tlb_match ? TAG : ASK;
                ASK: if(mapped) state <= TAG;
                TAG: if(issue_read) state <= READ;
                     else if(hit && !store && split) state <= PAIR;
                READ: if(last) state <= COMPLETE;
                COMPLETE: state <= PAIR;
                default: ;
            endcase
            if(state==IDLE || state==XLAT || mapped) ppn <= next_ppn;
            if(fast_store) stores <= stores + 1'b1;
            else if(fast_read && fetch) ihits <= ihits + 1'b1;
            else if(fast_read) dhits <= dhits + 1'b1;
            else if(state==TAG && (issue_write || (!store && hit) || issue_read)) begin
                beat <= 0;
                if(store) stores <= stores + 1'b1;
                else if(fetch && hit) ihits <= ihits + 1'b1;
                else if(fetch) ifills <= ifills + 1'b1;
                else if(hit) dhits <= dhits + 1'b1;
                else dfills <= dfills + 1'b1;
            end else if(fill) beat <= beat + 1'b1;
        end
    end
endmodule
