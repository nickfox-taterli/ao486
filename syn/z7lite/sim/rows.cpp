#include "Vescape_row.h"
#include "rows.h"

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

int main() try {
    Driver d;
    d.write(10,0);
    d.write(1,0);
    if(!(d.read(1)&1)) throw std::runtime_error("启动后没有置忙");
    d.write(1,0x01000100);
    for(int i=0;i<100;i++) d.step();
    // 算到一半就复位. 随后的首行要从第 0 列重新开始.
    verify_rows(d);
    // 包括额外四行和 GP0 读写. 多插一拍能出对图, 时间预算却会翻倍.
    if(d.ticks>=44000000) throw std::runtime_error("行计算没有做到每拍一步");
    printf("周期 %llu\n",(unsigned long long)d.ticks);
    return 0;
} catch(const std::exception &e) {
    fprintf(stderr,"%s\n",e.what());
    return 1;
}
