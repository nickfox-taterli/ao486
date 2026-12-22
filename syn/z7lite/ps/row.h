#pragma once
#include <cstdint>

// PL 执行客机时, ARM 在回送数据后先算下一点. 只交回步数和模方, 留给 486 自己上色.
// 起点和步长各是带 12 位小数的有符号数, 横向越过 16 位边界就回绕.
struct EscapeRow {
    uint32_t col=640,lines=0,points=0;
    uint32_t saved=0;
    bool due=false;
    int real=0,imag=0,stride=22;

    static uint32_t point(int a,int b) {
        // 第一步从零走到 (a,b). 以后每过 1,2,4,8... 步就换个检查点.
        // 只有两个定点坐标都一模一样才会提前结束. 后面必然重复, 客机仍收到完整的 768 步.
        int x=a,y=b;
        for(unsigned n=1;n<768;) {
            const int lastX=x,lastY=y;
            const unsigned end=n<384 ? n*2 : 768;
            do {
                // 逃逸那一步的平方可能超过有符号整数. 半径不超过 2 时才算下一步.
                uint32_t xx=uint32_t(x)*x,yy=uint32_t(y)*y;
                uint32_t radius=xx+yy;
                if(radius>67108864) {
                    unsigned level=radius>>18;
                    return n<<12 | (level>4095 ? 4095 : level);
                }
                y=((x*y)>>11)+b;
                x=((int(xx)-int(yy))>>12)+a;
                if(x==lastX && y==lastY) return 768<<12;
            } while(++n<end);
        }
        return 768<<12;
    }
    void prepare() {
        if(!due) return;
        saved=(col<<22)|point(real,imag);
        due=false;
    }
    void out(unsigned port,uint32_t value) {
        if(port==0x487c && !value) *this=EscapeRow{};
        if(col!=640) return;
        if(port==0x4874) stride=int16_t(value);
        if(port==0x4870) {
            real=int16_t(value);
            imag=int16_t(value>>16);
            col=0;
            due=true;
        }
    }
    uint32_t in(unsigned port) {
        if(port==0x4870) return 0x41395257;
        if(port==0x4874) return lines;
        if(port==0x487c) return points;
        if(port!=0x4878 || col>=640) return UINT32_MAX;
        // 直接调用设备的测试也能随取随算. 只有读走了结果, 列号和计数才往前走.
        prepare();
        real=int16_t(real+stride);
        if(++col==640) ++lines;
        else due=true;
        ++points;
        return saved;
    }
};
