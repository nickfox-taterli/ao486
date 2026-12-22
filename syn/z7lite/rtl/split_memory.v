`include "defines.v"

// 一次只挂一个请求, PS 读寄存器的先后顺序不影响这次请求.
// 分支清空了流水线也要等原来的回复, 不然旧指令会跑到新地址上.
module split_memory(
    input clk,
    input rst_n,
    input read_do,
`ifdef AO486_HP
    input read_hint,
`endif
    output reg read_done,
    output reg read_page_fault,
    output reg read_ac_fault,
    input [1:0] read_cpl,
    input [31:0] read_address,
    input [3:0] read_length,
    input read_lock,
    input read_rmw,
    output reg [63:0] read_data,
    input write_do,
    output reg write_done,
    output reg write_page_fault,
    output reg write_ac_fault,
    input [1:0] write_cpl,
    input [31:0] write_address,
    input [2:0] write_length,
    input write_lock,
    input write_rmw,
    input [31:0] write_data,
    input tlbcheck_do,
    output reg tlbcheck_done,
    output reg tlbcheck_page_fault,
    input [31:0] tlbcheck_address,
    input tlbcheck_rw,
    output dcache_busy,
    input tlbflushsingle_do,
    output reg tlbflushsingle_done,
    input [31:0] tlbflushsingle_address,
    input tlbflushall_do,
    input invdcode_do,
    output reg invdcode_done,
    input invddata_do,
    output reg invddata_done,
    input wbinvddata_do,
    output reg wbinvddata_done,
    input [1:0] prefetch_cpl,
    input [31:0] prefetch_eip,
    input [63:0] cs_cache,
    input cr0_pg,
    input cr0_wp,
    input cr0_am,
    input cr0_cd,
    input cr0_nw,
    input acflag,
    input [31:0] cr3,
    input prefetchfifo_accept_do,
    output reg [67:0] prefetchfifo_accept_data,
    output reg prefetchfifo_accept_empty,
    input pipeline_after_read_empty,
    input pipeline_after_prefetch_empty,
    output [31:0] tlb_code_pf_cr2,
    output [15:0] tlb_code_pf_error_code,
    output [31:0] tlb_check_pf_cr2,
    output [15:0] tlb_check_pf_error_code,
    output [31:0] tlb_write_pf_cr2,
    output [15:0] tlb_write_pf_error_code,
    output [31:0] tlb_read_pf_cr2,
    output [15:0] tlb_read_pf_error_code,
    input pr_reset,
    input rd_reset,
    input exe_reset,
    input wr_reset,
    input io_read_do,
    input [15:0] io_read_address,
    input [2:0] io_read_length,
    output [31:0] io_read_data,
    output reg io_read_done,
    input io_write_do,
    input [15:0] io_write_address,
    input [2:0] io_write_length,
    input [31:0] io_write_data,
    output reg io_write_done,
`ifdef AO486_HP
    output [62:0] ddr_req, input [35:0] ddr_rsp,
`endif
    input [3:0] host_rd_reg,
    output reg [31:0] host_rd_data,
    input host_wr_en,
    input [3:0] host_wr_reg,
    input [31:0] host_wr_data
);
    localparam IDLE=3'd0, FETCH=3'd1, LOAD=3'd2, STORE=3'd3,
               CHECK=3'd4, INP=3'd5, OUTP=3'd6;
    reg [2:0] op;
    reg [3:0] size;
    reg user_access, writable, paging, wp, align_check, at_front;
    reg [31:0] address, payload;
    reg [19:0] directory;
    reg killed;
    wire [31:0] ihits, dhits;
`ifdef AO486_HP
    wire to_ps, mapping, ddr_fault;
    wire [31:0] ifills, dfills, stores;
    wire [8:0] ide_pos;
    wire [31:0] ide_data;
    wire ide_ready;
    wire from_ide = to_ps && ide_ready;
    wire [2:0] visible = to_ps && !ide_ready ? op : IDLE;
`else
    reg [1:0] probe;
    wire [2:0] visible = probe == 0 ? op : IDLE;
`endif
    always @(*) case(host_rd_reg)
`ifdef AO486_HP
        11: host_rd_data = ifills;
        12: host_rd_data = dfills;
        13: host_rd_data = stores;
`endif
        9: host_rd_data = ihits;
        10: host_rd_data = dhits;
        1: host_rd_data = address;
        2: host_rd_data = payload;
`ifdef AO486_HP
        3: host_rd_data = {directory, 3'd0, (op==INP || op==OUTP) ? ide_pos : 9'd0};
`else
        3: host_rd_data = {directory, 12'd0};
`endif
`ifdef AO486_HP
        default: host_rd_data = {13'd0,1'b1,ddr_fault,mapping,3'd0,at_front,align_check,wp,paging,writable,user_access,size,visible};
`else
        default: host_rd_data = {19'd0,at_front,align_check,wp,paging,writable,user_access,size,visible};
`endif
    endcase

    // 一般回包写 1,2 备好数据, 再写 3 交卷. 常用的单字读和双字读各省一次写.
    reg [31:0] lo, hi;
    wire fast32 = host_wr_reg == 5;
    wire fast64 = host_wr_reg == 6;
    wire host_finish = host_wr_en && (host_wr_reg == 3 || fast32 || fast64) && visible != IDLE;
    wire [63:0] cached;
`ifdef AO486_HP
    wire hp_reply;
    wire [63:0] hp_data;
    wire local_reply = hp_reply || from_ide;
    assign cached = from_ide ? {32'd0,ide_data} : hp_data;
    wire [3:0] local_bytes;
`else
    wire [3:0] local_bytes = size;
    wire can_probe, hit;
    wire take = probe == 2;
    wire local_reply = take && hit;
`endif
    wire finish = local_reply || host_finish;
    // PS 只会回复已经交给它的请求. 先按总线写使能选数据和长度, 别让段界限加减器等完页表比较.
    wire [63:0] host_value = fast32 ? {32'd0,host_wr_data} : {fast64 ? host_wr_data : hi,lo};
    wire [63:0] value = host_finish ? host_value : cached;
    wire [3:0] nbytes = host_finish ? (fast32 || fast64 ? size : host_wr_data[3:0]) : local_bytes;
    wire status_reply = host_finish && host_wr_reg == 3;
    wire page_fault = status_reply && host_wr_data[4];
    wire ac_fault = status_reply && host_wr_data[5];
    wire retry = status_reply && host_wr_data[6];
    wire cancel = (op == FETCH && pr_reset) || ((op == LOAD || op == INP) && rd_reset)
               || ((op == STORE || op == OUTP) && wr_reset) || (op == CHECK && exe_reset);
    wire commit = finish && !cancel && !killed && !retry;
    wire success = commit && !page_fault && !ac_fault;

`ifdef AO486_HP
    // 空闲这拍先看看哪个页号可能用得上. 遇到流水线取消或仲裁改变, 缓存会自行重查.
    // 读还在等前面的指令时优先猜取指. 就算猜错, 下一拍也会核对全部标记.
    wire guess_load = read_hint && pipeline_after_read_empty;
    wire [8:0] early_index = write_do ? write_address[20:12] : guess_load ? read_address[20:12] : pc[20:12];
    // PS 在中间换设备或提前终止时, 可以从寄存器 3 读回本扇区已经取走的字节数.
    ide_read ide(
        .clk(clk), .rst_n(rst_n), .host_wr_en(host_wr_en), .host_wr_reg(host_wr_reg),
        .host_wr_data(host_wr_data), .request(op==INP && address[15:0]==16'h1f0),
        .size(size), .accept(to_ps && !killed && !cancel),
        .ready(ide_ready), .data(ide_data), .position(ide_pos)
    );
    hp_cache cache(
        .early_index(early_index), .early_data(guess_load),
        .early_offset(guess_load ? read_address[11:3] : pc[11:3]),
        .clk(clk), .rst_n(rst_n), .op(op), .size(size), .address(address), .payload(payload),
        .paging(paging), .user_access(user_access), .writable(writable), .wp(wp), .align_check(align_check),
        .purge(tlbflushall_do || tlbflushsingle_do || invdcode_do || invddata_do || wbinvddata_do),
        .killed(killed || cancel), .host_finish(host_finish || from_ide),
        .host_wr_en(host_wr_en), .host_wr_reg(host_wr_reg), .host_wr_data(host_wr_data),
        .visible(to_ps), .mapping(mapping), .fault(ddr_fault),
        .done(hp_reply), .length(local_bytes), .answer(hp_data),
        .ddr_req(ddr_req), .ddr_rsp(ddr_rsp),
        .ihits(ihits), .dhits(dhits), .ifills(ifills), .dfills(dfills), .stores(stores)
    );
`else
    wire bypass = host_wr_reg == 3 && host_wr_data[10];
    hot_cache cache(
        .clk(clk), .rst_n(rst_n), .control(host_wr_en && host_wr_reg == 7), .enable(host_wr_data[0]),
        .purge(tlbflushall_do || tlbflushsingle_do || invdcode_do || invddata_do || wbinvddata_do),
        .address(address), .size(size), .paging(paging), .user_access(user_access),
        .fetch(op==FETCH), .load(op==LOAD), .store(op==STORE), .rmw(writable),
        .take(take && !cancel && !killed), .fill(success && !local_reply),
        .cacheable(!bypass && (op!=FETCH || nbytes==8)), .answer(value), .payload(payload),
        .can_probe(can_probe), .hit(hit), .cached(cached), .ihits(ihits), .dhits(dhits)
    );
`endif

    wire [31:0] pc;
    wire [4:0] room;
    wire code_user, limit;
    wire [3:0] count = room >= 8 ? 4'd8 : room[3:0];
    prefetch pointer(
        .clk(clk), .rst_n(rst_n), .pr_reset(pr_reset),
        .prefetch_cpl(prefetch_cpl), .prefetch_eip(prefetch_eip), .cs_cache(cs_cache),
        .prefetch_address(pc), .prefetch_length(room), .prefetch_su(code_user),
        .prefetched_do(success && op == FETCH), .prefetched_length({1'b0,nbytes}),
        .prefetchfifo_signal_limit_do(limit)
    );

    always @(posedge clk) begin
        if(host_wr_en && host_wr_reg == 1) lo <= host_wr_data;
        if(host_wr_en && host_wr_reg == 2) hi <= host_wr_data;
        if(!rst_n) begin
            op <= IDLE;
`ifndef AO486_HP
            probe <= 0;
`endif
            killed <= 0;
        end else if(op != IDLE) begin
            if(cancel) killed <= 1;
`ifndef AO486_HP
            // BRAM 同步读需要一拍, 等标签比较完才让 PS 看见未命中的请求.
            if(probe != 0) probe <= probe == 1 ? 2 : 0;
`endif
            if(finish) op <= IDLE;
        end else begin
            killed <= 0;
            paging <= cr0_pg;
            wp <= cr0_wp;
            align_check <= cr0_am && acflag;
            directory <= cr3[31:12];
            at_front <= 1;
            // 提交写优先. 读等到前面没有尚未完成的指令, 避免重复读外设.
            if(write_do && !wr_reset) begin
                op <= STORE;
                address <= write_address;
                payload <= write_data;
                size <= {1'b0,write_length};
                user_access <= &write_cpl;
                writable <= 1;
            end else if(io_write_do && !io_write_done && !wr_reset) begin
                op <= OUTP;
                address <= {16'd0,io_write_address};
                payload <= io_write_data;
                size <= {1'b0,io_write_length};
            end else if(tlbcheck_do && !tlbcheck_done && !tlbcheck_page_fault && !exe_reset) begin
                op <= CHECK;
                address <= tlbcheck_address;
                size <= 1;
                user_access <= 0;
                writable <= tlbcheck_rw;
            end else if(read_do && pipeline_after_read_empty && !rd_reset) begin
                op <= LOAD;
`ifndef AO486_HP
                if(can_probe && !read_rmw) probe <= 1;
`endif
                address <= read_address;
                size <= read_length;
                user_access <= &read_cpl;
                writable <= read_rmw;
            end else if(io_read_do && pipeline_after_read_empty && !rd_reset) begin
                op <= INP;
                address <= {16'd0,io_read_address};
                size <= {1'b0,io_read_length};
            // 译码器这拍能拿完上一组字节, 下一组就能出发. 数据请求, 跳转和段末仍然优先.
            end else if((prefetchfifo_accept_empty || prefetchfifo_accept_do) && !pr_reset && room != 0) begin
                op <= FETCH;
`ifndef AO486_HP
                if(can_probe) probe <= 1;
`endif
                address <= pc;
                size <= count;
                user_access <= code_user;
                writable <= 0;
                at_front <= pipeline_after_prefetch_empty;
            end
        end
    end

    // 段界限和取指页错都作为队首标记, 只有真正译码到这里才触发异常.
    always @(posedge clk) begin
        if(!rst_n || pr_reset || prefetchfifo_accept_do) prefetchfifo_accept_empty <= 1;
        else if(commit && op == FETCH) begin
            prefetchfifo_accept_empty <= 0;
            prefetchfifo_accept_data <= {page_fault ? `PREFETCH_PF_FAULT : nbytes, value};
        end else if(prefetchfifo_accept_empty && room == 0) begin
            prefetchfifo_accept_empty <= 0;
            prefetchfifo_accept_data[67:64] <= `PREFETCH_GP_FAULT;
        end
    end

    // 数据异常在流水线清掉那一级前保持. 取指可能提前报错, 单独存它的 CR2.
    reg [31:0] bad_data, bad_pc;
    reg [2:0] error_data, error_pc;
    assign tlb_code_pf_cr2 = bad_pc;
    assign tlb_code_pf_error_code = {13'd0,error_pc};
    assign tlb_check_pf_cr2 = bad_data;
    assign tlb_read_pf_cr2 = bad_data;
    assign tlb_write_pf_cr2 = bad_data;
    assign tlb_check_pf_error_code = {13'd0,error_data};
    assign tlb_read_pf_error_code = {13'd0,error_data};
    assign tlb_write_pf_error_code = {13'd0,error_data};
    assign io_read_data = read_data[31:0];
    assign dcache_busy = 0;
    always @(posedge clk) begin
        if(commit && page_fault && op == FETCH) begin
            bad_pc <= address;
            error_pc <= host_wr_data[9:7];
        end
        if(commit && page_fault && op != FETCH) begin
            bad_data <= lo;
            error_data <= host_wr_data[9:7];
        end
        if(success && (op == LOAD || op == INP)) read_data <= value;
        if(!rst_n || rd_reset) begin
            read_page_fault <= 0;
            read_ac_fault <= 0;
        end else if(commit && op == LOAD) begin
            read_page_fault <= page_fault;
            read_ac_fault <= ac_fault;
        end
        if(!rst_n || wr_reset) begin
            write_page_fault <= 0;
            write_ac_fault <= 0;
        end else if(commit && op == STORE) begin
            write_page_fault <= page_fault;
            write_ac_fault <= ac_fault;
        end
        if(!rst_n || exe_reset) tlbcheck_page_fault <= 0;
        else if(commit && op == CHECK) tlbcheck_page_fault <= page_fault;

        read_done <= rst_n && success && op == LOAD;
        write_done <= rst_n && success && op == STORE;
        tlbcheck_done <= rst_n && success && op == CHECK;
        io_read_done <= rst_n && success && op == INP;
        io_write_done <= rst_n && success && op == OUTP;
        // 两种缓存都是写穿的. 这里只等旧映射失效, 不需要回写脏行.
        tlbflushsingle_done <= rst_n && tlbflushsingle_do && !tlbflushsingle_done;
        invdcode_done <= rst_n && invdcode_do && !invdcode_done;
        invddata_done <= rst_n && invddata_do && !invddata_done;
        wbinvddata_done <= rst_n && wbinvddata_do && !wbinvddata_done;
    end
endmodule
