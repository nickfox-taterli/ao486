// PS 填页表缓存, PL 命中后自己走 HP0. 指令和数据按物理地址共用缓存.
// 写一定等到 DDR 应答. 这样改代码或通过别名读, 都能看到刚写的新内容.
module hp_cache(
    input clk, input rst_n,
    input [2:0] op, input [3:0] size, input [31:0] address, payload,
    input paging, user_access, writable, wp, align_check,
    input purge, killed, host_finish,
    input host_wr_en, input [3:0] host_wr_reg, input [31:0] host_wr_data,
    output visible, output mapping, output reg fault,
    output done, output [3:0] length, output [31:0] answer,
    output [62:0] ddr_req, input [34:0] ddr_rsp,
    output reg [31:0] ihits, dhits, ifills, dfills, stores
);
    localparam FETCH=3'd1, LOAD=3'd2, STORE=3'd3;
    localparam IDLE=3'd0, XLAT=3'd1, ASK=3'd2, TAG=3'd3, READ=3'd4,
               WRITE=3'd5, COMPLETE=3'd6, PASS=3'd7;
    reg [2:0] state;
    reg enabled;
    wire control = host_wr_en && host_wr_reg==7;
    wire mapped = host_wr_en && host_wr_reg==8 && state==ASK;
    wire invalidate = host_wr_en && host_wr_reg==9;
    wire fetch = op==FETCH;
    wire store = op==STORE;
    wire [3:0] left = 4'd4 - {2'd0,address[1:0]};
    wire unaligned = (size==2 && address[0]) || (size==4 && |address[1:0]);
    // 宽读, 跨字和可能触发 #AC 的访问交回 PS. 取指可只交付到字末.
    wire eligible = fetch || ((op==LOAD || store) && size<=left &&
                                !(user_access && align_check && unaligned));
    assign length = size<left ? size : left;
    assign visible = state==ASK || state==PASS;
    assign mapping = state==ASK;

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
    always @(posedge clk) begin
        tq <= tlb[ti];
        if(clearing || (mapped && !killed && !reset_tlb))
            tlb[clearing ? index[8:0] : ti] <= clearing ? 50'd0 : {key,writable,host_wr_data[14:0]};
    end
    wire tlb_match = !clearing && !reset_tlb && tq[49:16]==key && (!writable || tq[15]);
    wire [14:0] next_ppn = mapped ? host_wr_data[14:0] : tq[14:0];
    reg [14:0] ppn;
    wire [24:0] word_addr = {ppn,address[11:2]};

    // 每行 4 个双字. 虚拟地址只提供页内偏移, 比较和替换都用同一个物理行号.
    wire [14:0] ri = {next_ppn[4:0],address[11:2]};
    wire [12:0] line = word_addr[14:2];
    wire [25:0] tag = {depoch,ppn[14:5]};
    (* ram_style="block" *) reg [25:0] tags [0:8191];
    reg [25:0] tag_q;
    wire hit = tag_q==tag && !clearing;
    wire fill = state==READ && ddr_rsp[32];
    wire last = ddr_rsp[33];
    wire [12:0] tag_w = clearing ? index : invalidate ? host_wr_data[16:4] : line;
    always @(posedge clk) begin
        tag_q <= tags[ri[14:2]];
        if(clearing || invalidate || (fill && last))
            tags[tag_w] <= clearing || invalidate ? 26'd0 : tag;
    end

    wire [4:0] shift = {address[1:0],3'd0};
    wire [31:0] data = payload << shift;
    wire [3:0] mask = (size==1 ? 4'h1 : size==2 ? 4'h3 : 4'hf) << address[1:0];
    wire issue_read = state==TAG && !store && !hit;
    wire issue_write = state==TAG && store;
    assign ddr_req = {issue_read,issue_write,word_addr,data,mask};
    reg [1:0] beat;
    reg [31:0] saved;
    wire [14:0] di = {line,fill ? beat : word_addr[1:0]};
    wire [31:0] updated = fill ? ddr_rsp[31:0] : data;
    (* ram_style="block" *) reg [31:0] words [0:32767];
    reg [31:0] word_q;
    integer i;
    always @(posedge clk) begin
        word_q <= words[ri];
        for(i=0;i<4;i=i+1) begin
            if(fill || (issue_write && hit && mask[i]))
                words[di][i*8+:8] <= updated[i*8+:8];
        end
        if(fill && beat==word_addr[1:0]) saved <= ddr_rsp[31:0];
    end
    wire [31:0] shifted = (state==COMPLETE ? saved : word_q) >> shift;
    assign answer = {length==4 ? shifted[31:24] : 8'd0, length>=3 ? shifted[23:16] : 8'd0,
                     length>=2 ? shifted[15:8] : 8'd0, shifted[7:0]};
    assign done = (state==TAG && hit && !store) || state==COMPLETE ||
                  (state==WRITE && last) || (mapped && killed);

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
                    else if(!clearing) state <= XLAT;
                end
                XLAT: state <= tlb_match ? TAG : ASK;
                ASK: if(mapped) state <= TAG;
                TAG: state <= store ? WRITE : READ;
                READ: if(last) state <= COMPLETE;
                default: ;
            endcase
            if(state==XLAT || mapped) ppn <= next_ppn;
            if(state==TAG) begin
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
