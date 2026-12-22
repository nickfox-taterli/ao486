// CPU 的乘法器入口有 33 位. 无符号 MUL 和有符号 IMUL 共用它, 每拍都可以换操作数.
module mult_test;
    reg clk = 0;
    reg signed [32:0] a,b;
    reg signed [65:0] previous;
    wire signed [65:0] result;
    reg [32:0] sample[0:14];
    integer i,j,checks=0;
    simple_mult #(.widtha(33),.widthb(33),.widthp(66)) dut(.clk(clk),.a(a),.b(b),.out(result));
    task step;
        input signed [32:0] lhs, rhs;
        begin
            a=lhs;
            b=rhs;
            #1 clk=1;
            #1 clk=0;
            if(checks!=0 && previous!==result)
                $fatal(1,"第 %d 次乘法结果不符, 应为 %h, 收到 %h",checks,previous,result);
            previous=lhs*rhs;
            checks=checks+1;
        end
    endtask
    initial begin
        sample[0]=0;
        sample[1]=1;
        sample[2]=-1;
        sample[3]=33'h100000000;
        sample[4]=33'h0ffffffff;
        sample[5]=33'h07fffffff;
        sample[6]=33'h080000000;
        sample[7]=33'h180000000;
        sample[8]=33'h00001ffff;
        sample[9]=33'h000020000;
        sample[10]=-33'sh20001;
        sample[11]=-33'sh20000;
        sample[12]=33'h000008000;
        sample[13]=33'h00000ffff;
        sample[14]=33'h1ffff8000;
        for(i=0;i<15;i=i+1)
            for(j=0;j<15;j=j+1) step(sample[i],sample[j]);
        for(i=0;i<100000;i=i+1)
            step({$random,$random},{$random,$random});
        step(0,0);
        $display("33x33 %0d PASS",checks-1);
    end
endmodule
