#pragma once
#include <cstdint>
#include <cstdio>
#include <stdexcept>

// 参考值按 64 位有符号整数算, 不依赖硬件里乘法器的位宽和截位位置.
static uint32_t sample(int real,int imag) {
    int64_t x=0,y=0;
    for(unsigned n=0;n<768;n++) {
        int64_t rr=x*x+y*y;
        if(rr>67108864) {
            auto level=uint32_t(rr/262144);
            return n<<12 | (level>4095 ? 4095 : level);
        }
        int64_t nx=((x*x-y*y)>>12)+real;
        y=((x*y)>>11)+imag;
        x=nx;
    }
    return 768<<12;
}

template<class B>
static uint32_t verify_line(B &bus,int real,int imag,int stride) {
    bus.write(3,uint16_t(stride));
    bus.write(1,uint16_t(real) | (uint32_t(uint16_t(imag))<<16));
    uint32_t sum=0;
    // 软件模型每次只走一拍. 最慢的一行也不该超过 640*769*2 拍.
    for(unsigned k=0;bus.read(1)!=0x4d424c30;k++)
        if(k>1000000) throw std::runtime_error("分形行计算超时");
    for(unsigned j=0;j<640;j++) {
        // 倒着取, 连续两行不能串, 也不能靠读次数来猜列号.
        unsigned col=639-j;
        bus.write(2,col);
        uint32_t got=bus.read(2);
        uint32_t expected=col<<22 | sample(int16_t(real+int(col)*stride),imag);
        if(got!=expected) {
            fprintf(stderr,"起点 %d,%d 步长 %d 列 %u 实际 %08x 参考 %08x\n",
                    real,imag,stride,col,got,expected);
            throw std::runtime_error("分形点的步数或模方不一致");
        }
        sum+=(got>>12)&1023;
    }
    return sum;
}

template<class B>
static void verify_rows(B &bus) {
    bus.write(10,0);
    if(bus.read(1)!=0x4d424c30) throw std::runtime_error("位流里没有空闲的分形计算单元");
    // 覆盖刚好落在边界, 不逃逸, 负步长和起点溢出回绕.
    verify_line(bus,8192,0,0);
    verify_line(bus,0,0,0);
    verify_line(bus,4470,-418,-22);
    verify_line(bus,32767,-32768,997);
    uint32_t total=0;
    for(int i=0;i<384;i++) total+=verify_line(bus,-9589,22*i-4213,22);
    if(total!=41523655) throw std::runtime_error("分形图总步数不对");
    printf("Z7 GP0 640x384 %u PASS\n",total);
}
