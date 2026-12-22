`timescale 1ns/1ps
module physical_tb;
    bit clk, rst_n;
    always #5 clk=~clk;
    bit [2:0] op;
    bit [3:0] size;
    bit [8:0] early_index=9'h1ff, early_offset;
    bit [31:0] address,payload;
    bit early_data,paging=1,user_access,writable,wp=1,align_check,purge,killed,host_finish;
    bit host_wr_en;
    bit [3:0] host_wr_reg;
    bit [31:0] host_wr_data;
    wire visible,mapping,fault,done;
    wire [3:0] length;
    wire [63:0] answer;
    wire [31:0] ihits,dhits,ifills,dfills,stores;
    wire [62:0] ddr_req;
    bit [35:0] ddr_rsp;
    hp_cache dut(.*);
    task automatic step;
        @(negedge clk);
    endtask
    task automatic check(input bit good);
        if(!good) $fatal(1,"缓存结果不对, t=%0t, state=%0d, addr=%08x, ans=%08x",
                         $time,dut.state,address,answer);
    endtask
    task automatic write_gp(input [3:0] r, input [31:0] data);
        host_wr_en=1; host_wr_reg=r; host_wr_data=data; step();
        host_wr_en=0;
    endtask
    task automatic access_mem(input [2:0] cmd,input [31:0] addr,input [3:0] n,input bit expect_map);
        op=cmd; address=addr; size=n; writable=cmd==3;
        step(); step();
        check(visible==expect_map && mapping==expect_map);
        if(expect_map) write_gp(8,32'h2123);
    endtask
    task automatic fill_line;
        check(ddr_req[62:61]==2 && ddr_req[60:36]=={15'h2123,address[11:2]});
        step();
        for(integer i=0;i<4;i++) begin
            step(); ddr_rsp={1'b0,i==3,1'b1,32'h76543210+i}; step(); ddr_rsp=0;
        end
    endtask
    task automatic expect_read(input [63:0] a,input [3:0] n);
        check(done && length==n && answer==a && !fault);
        step(); op=0;
    endtask
    initial begin
        step(); rst_n=1; write_gp(7,1); repeat(8193) step();
        access_mem(1,32'h40000205,8,1); fill_line(); expect_read(32'h765432,3);
        access_mem(2,32'h40000204,4,0); expect_read(32'h76543211,4);
        // 同一个虚拟页读过不等于可以写. 重新申请, 然后检查字节使能.
        payload=32'hffffaa55;
        access_mem(3,32'h40000206,2,1);
        check(ddr_req[62:61]==1 && ddr_req[35:20]==16'haa55 && ddr_req[3:0]==12);
        check(done); step(); op=0;
        // 故意压住 B 应答. 已经在缓存里的代码能马上读到新内容.
        access_mem(1,32'h40000204,8,0); expect_read(32'haa553211,4);
        // 新虚拟页却必须等到写入落地才能提交给 ARM.
        access_mem(1,32'h20000204,8,0);
        repeat(4) begin step(); check(!visible && !done && ddr_req[62:61]==0); end
        ddr_rsp={3'b010,32'd0}; step(); ddr_rsp=0;
        check(mapping && visible); write_gp(8,32'h2123); expect_read(32'haa553211,4);
        access_mem(1,32'h20000200,8,0); expect_read(64'haa55321176543210,8);
        access_mem(1,32'h20000201,8,0); expect_read(64'h00aa553211765432,7);
        access_mem(2,32'h20000202,6,0); expect_read(48'haa5532117654,6);
        access_mem(2,32'h20000203,4,0); expect_read(32'h55321176,4);
        access_mem(2,32'h20000208,8,0); expect_read(64'h7654321376543212,8);
        user_access=1;
        access_mem(2,32'h20000206,2,1); expect_read(32'haa55,2);
        wp=0;
        access_mem(2,32'h20000206,1,1); expect_read(32'h55,1);
        purge=1; step(); purge=0;
        access_mem(1,32'h20000205,2,1); expect_read(32'h5532,2);
        // PS 改完页表的 A/D 位后能单独踢掉对应的缓存行.
        write_gp(9,32'h02123206);
        access_mem(2,32'h20000204,4,0); fill_line(); expect_read(32'h76543211,4);
        check(ihits==5 && dhits==6 && ifills==1 && dfills==1 && stores==1);
        access_mem(2,32'h20000206,4,0); check(!done); step(); expect_read(32'h32127654,4);
        access_mem(2,32'h20000207,2,0); check(!done); step(); expect_read(16'h1276,2);
        access_mem(2,32'h20000215,4,0); fill_line(); check(!done); step(); expect_read(32'h12765432,4);
        op=2; size=4; address=32'h2000020d; step();
        check(visible && !mapping);
        host_finish=1; step(); op=0; host_finish=0;
        align_check=1; op=2; size=2; address=32'h20000205; step();
        check(visible && !mapping);
        host_finish=1; step(); op=0; host_finish=0;
        align_check=0; op=1; size=8; address=32'h80000200; step(); step();
        check(mapping); killed=1; write_gp(8,0);
        killed=0; op=0; step();
        access_mem(1,32'h80000200,8,1); expect_read(64'h7654321176543210,8);
        dut.tepoch=20'hfffff; purge=1; step(); purge=0;
        check(dut.clearing); repeat(8193) step();
        access_mem(1,32'h80000200,8,1); fill_line(); expect_read(64'h7654321176543210,8);
        access_mem(1,32'h80000228,8,0); fill_line(); expect_read(64'h7654321376543212,8);
        // 写之后紧跟写, 然后读另一行. 两次都得等前一笔排空, 计数也不能重复.
        access_mem(3,32'h80000228,4,1); check(done && ddr_req[61]); step();
        access_mem(3,32'h8000022c,4,0);
        repeat(6) begin check(!done && ddr_req[62:61]==0); step(); end
        ddr_rsp={3'b010,32'd0}; step(); ddr_rsp=0;
        check(done && ddr_req[61]); step();
        access_mem(2,32'h80000230,4,0);
        repeat(4) begin check(!done && ddr_req[62:61]==0); step(); end
        ddr_rsp={3'b010,32'd0}; step(); ddr_rsp=0;
        fill_line(); expect_read(32'h76543210,4);
        check(stores==3 && dfills==3);
        // 主控给了名额, 一拍内收旧应答并交出新写. 再连写一笔, 命中读可用, 交给 PS 的访问仍得等.
        payload=32'h80abcdef;
        access_mem(3,32'h80000228,4,0); check(done && ddr_req[61]); step();
        payload=32'h97654321;
        access_mem(3,32'h8000022c,4,0); check(!done);
        ddr_rsp={4'b1010,32'd0}; #1; check(done && ddr_req[61]); step(); ddr_rsp=0;
        payload=32'h5432;
        access_mem(3,32'h8000022a,2,0); check(!done);
        ddr_rsp={4'b1000,32'd0}; #1; check(done && ddr_req[61]); step(); ddr_rsp=0;
        access_mem(2,32'h80000228,8,0); expect_read(64'h976543215432cdef,8);
        op=5; step();
        repeat(4) begin check(!done && !visible && ddr_req[62:61]==0);step();end
        ddr_rsp={4'b0010,32'd0};step();ddr_rsp=0;
        check(visible && stores==6);
        host_finish=1;step();op=0;host_finish=0;
        // 真正发出请求的第一拍就能读到命中行. 换低九位索引时, 高位相同也不能错用.
        early_index=0; op=0; step();
        op=2; size=4; address=32'h80000230; step();
        expect_read(32'h76543210,4);
        early_index=0; step();
        op=2; address=32'h80001230; step();
        check(!done && !visible); step(); check(visible && mapping);
        write_gp(8,32'h2124); check(ddr_req[60:46]==15'h2124 && ddr_req[62]);
        step();
        for(integer i=0;i<4;i++) begin
            ddr_rsp={1'b0,i==3,1'b1,32'h10203040+i}; step(); ddr_rsp=0;
        end
        expect_read(32'h10203040,4);
        // 偏移相同, 两个物理页末五位不同. 首次切页必须重读, 同页下一次才可以当拍返回.
        early_index=1; early_offset=9'h046; step();
        op=1; size=8; #1; check(!done); step();
        expect_read(64'h1020304110203040,8);
        step(); op=1; address=32'h80001231; #1;
        expect_read(64'h0010203041102030,7);
        early_offset=9'h047; step(); op=1; #1; check(!done); step();
        expect_read(64'h0010203041102030,7);
        // 上一次读的数据页不对, 重读后下一次就可以提前返回. 跨半行和 #AC 不能走捷径.
        access_mem(2,32'h80000230,4,0); expect_read(32'h76543210,4);
        early_data=1; early_offset=9'h046; step(); op=2; size=4; address=32'h80001231; #1;
        check(!done); step(); expect_read(32'h41102030,4);
        step(); op=2; #1; expect_read(32'h41102030,4);
        step(); op=2; address=32'h80001237; #1; check(!done); step(); check(!done);
        step(); expect_read(32'h20304210,4);
        step(); op=2; align_check=1; #1; check(!done); step(); check(visible && !mapping);
        host_finish=1; step(); host_finish=0; op=0; align_check=0; early_data=0; address=32'h80001231; size=8;
        // PS 在预读那一拍改了对应的页表项, 旧行就算读出来了也得丢掉.
        early_offset=9'h046; write_gp(9,32'h02124230);
        op=1; #1; check(!done); step(); check(ddr_req[62]);
        step();
        for(integer i=0;i<4;i++) begin
            ddr_rsp={1'b0,i==3,1'b1,32'h10204050+i}; step(); ddr_rsp=0;
        end
        expect_read(64'h0010204051102040,7);
        step(); op=1; purge=1; #1; check(!done); step(); purge=0; step(); check(mapping);
        write_gp(8,32'h2124); expect_read(64'h0010204051102040,7);
        // 提前读取的页仍须遵守用户权限, 写权限和撤销映射.
        early_index=1; size=4; address=32'h80001230; step();
        op=3; writable=1; step();
        check(!done && !ddr_req[61]); step(); check(mapping);
        host_finish=1; step(); op=0; host_finish=0; writable=0;
        step(); user_access=0; op=2; step(); check(!done); step(); check(mapping);
        host_finish=1; step(); op=0; host_finish=0; user_access=1;
        step(); op=2; purge=1; step(); purge=0; check(!done); step(); check(mapping);
        host_finish=1; step(); op=0; host_finish=0;
        // 切到新的页表槽, 让 PS 回一页已经驻留的缓存. 两次写中间故意把队列堵住.
        early_index=9'h1ff; payload=32'h89abcdef;
        access_mem(3,32'h80002237,4,1);
        check(ddr_req[61] && ddr_req[60:36]=={15'h2123,10'h08d} &&
              ddr_req[35:28]==8'hef && ddr_req[3:0]==8 && !done); step();
        repeat(5) begin check(!done && !visible && ddr_req[62:61]==0); step(); end
        ddr_rsp={4'b1000,32'd0}; #1;
        check(ddr_req[61] && ddr_req[60:36]=={15'h2123,10'h08e} &&
              ddr_req[27:4]==24'h89abcd && ddr_req[3:0]==7 && done); step(); ddr_rsp=0;
        access_mem(2,32'h80002237,4,0); check(!done); step(); expect_read(32'h89abcdef,4);
        access_mem(2,32'h80002234,4,0); expect_read(32'hef543211,4);
        access_mem(2,32'h80002238,4,0); expect_read(32'h7689abcd,4);
        check(stores==8);
        ddr_rsp={4'b0010,32'd0}; step(); ddr_rsp=0;
        // 再换到不同的页表槽. 第一次查表就要能拼出正确的两个半行.
        access_mem(2,32'h80003237,4,1); check(!done); step(); expect_read(32'h89abcdef,4);
        op=3; size=2; address=32'h80003fff; step();
        check(visible && !mapping && !ddr_req[61]);
        host_finish=1; step(); op=0; host_finish=0;
        align_check=1; op=3; size=4; address=32'h80003237; step();
        check(visible && !mapping && !ddr_req[61]);
        host_finish=1; step(); host_finish=0; op=0; align_check=0;
        // 先拿到写权限. 下一次单字写的第一拍就交给 HP0, 紧接着换掉输入并预读同一行.
        payload=32'h90807060;
        access_mem(3,32'h80004234,4,1);
        check(done && ddr_req[61]); step(); op=0;
        early_index=4; early_offset=9'h046; early_data=1;
        ddr_rsp={4'b0010,32'd0}; step(); ddr_rsp=0;
        payload=32'h0000fead; size=2; address=32'h80004235; op=3; #1;
        check(done && ddr_req[61] && ddr_req[60:36]=={15'h2123,10'h08d} &&
              ddr_req[27:12]==16'hfead && ddr_req[3:0]==6);
        step(); op=0; payload=0; address=32'h2000; size=1; writable=0;
        check(!done && !ddr_req[61]); step();
        address=32'h80004234; op=2; size=4; #1;
        check(!done && !visible); step(); expect_read(32'h90fead60,4);
        step(); op=1; #1; expect_read(32'h90fead60,4);
        // 写队列没空位时不能抢跑. 后来有位置了, 也只能发一次.
        step(); op=3; size=1; writable=1; payload=8'h5c; #1;
        repeat(4) begin check(!done && !ddr_req[61]); step(); end
        ddr_rsp={4'b1000,32'd0}; #1;
        check(done && ddr_req[61] && ddr_req[3:0]==1);
        step(); op=0; ddr_rsp={4'b0010,32'd0}; step(); ddr_rsp=0;
        op=2; writable=0; size=4; #1; expect_read(32'h90fead5c,4);
        check(stores==11);
        $display("PTE + cache PASS");
        $finish;
    end
endmodule
