#include "Vescape_row.h"
#include "rows.h"
#include "../ps/orbit.h"

struct Driver {
    Vescape_row dut;
    uint64_t ticks=0;
    void step() {
        dut.clk=0;
        dut.eval();
        dut.clk=1;
        dut.eval();
        ticks++;
    }
    void write(unsigned reg,unsigned value) {
        dut.wr_reg=reg;
        dut.wr_data=value;
        dut.wr_en=1;
        dut.reset=reg==10;
        step();
        dut.wr_en=0;
        dut.reset=0;
    }
    unsigned read(unsigned reg) {
        step();
        return reg==1 ? 0x4d424c30|dut.busy : dut.result;
    }
};

// 实部 -8191 的点要走满 768 步, 另一组是 24577, 只走一步就越界.
static void staggered(Driver &d) {
    d.write(3,32768);
    d.write(1,uint16_t(-8191));
    for(int k=0;k<1024;k++) {
        if(!(d.read(1)&1)) throw std::runtime_error("部分列写完就提前放行了");
    }
    // 中途改步长和启动下一行都应该无效, 否则先结束的两路会被下一行覆盖.
    d.write(3,1);
    d.write(1,0x08000000);
    for(int k=0;d.read(1)&1;k++) {
        if(k>=125000) throw std::runtime_error("长短两组等不到同一行");
    }
    for(unsigned j=0;j<640;j++) {
        unsigned col=j*239%640;
        d.write(2,col);
        unsigned expect=(col<<22)|sample(col&1?24577:-8191,0);
        if(d.read(2)!=expect) throw std::runtime_error("交错读回时串列了");
        d.write(2,640+(j%384));
        if(d.read(2)!=expect) throw std::runtime_error("列号超出范围却换掉了本次读数");
    }
}

static void compare_work(Driver &d) {
    unsigned work=0,busy=0;
    for(int i=0;i<384;i++) {
        unsigned lane[4]={};
        for(int j=0;j<640;j++) orbit(-9589+j*22,i*22-4213,&lane[j%4]);
        unsigned longest=0;
        for(auto n:lane) {
            work+=n;
            if(n>longest) longest=n;
        }
        // 每路要交 160 列. 慢的一路算完再放行, 两次启动写和每列的一写一读另算.
        auto begin=d.ticks;
        verify_line(d,-9589,i*22-4213,22);
        if(d.ticks-begin!=longest+160+2+640*2)
            throw std::runtime_error("PL 每行忙的时间和两套软件的迭代数不符");
        busy+=longest+160;
    }
    if(work!=6458079 || busy!=1868374) throw std::runtime_error("首屏迭代次数不符");
    printf("首屏实际迭代 %u, 四路忙 %u 拍, 384 行逐行对上\n",work,busy);
}

int main() try {
    Driver d;
    d.write(10,0);
    d.write(1,0);
    if(!(d.read(1)&1)) throw std::runtime_error("启动后没有置忙");
    d.write(1,0x01000100);
    for(int i=0;i<100;i++) d.step();
    // 算到一半就复位. 随后的首行要从第 0 列重新开始.
    verify_rows(d);
    // 预算包括额外四行和所有 GP0 读写. 少算几路也能出对图, 但用时会超标.
    if(d.ticks>=2500000) throw std::runtime_error("四路并行和重复检测的行计算超时");
    printf("周期 %llu\n",(unsigned long long)d.ticks);
    compare_work(d);
    staggered(d);
    unsigned state=173;
    auto next=[&]() { state=1664525*state+1013904223; return int16_t(state>>16); };
    for(unsigned k=0;k<96;k++) {
        int a=next(),b=next(),stride=next();
        verify_line(d,a,b,stride);
    }
    printf("四路乱序取点和 96 行随机坐标通过\n");
    return 0;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
