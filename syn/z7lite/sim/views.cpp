#include <cstdio>
#include <cstring>
#include "row.h"
#define Z7_COOP
#define Z7_MOCK_PORTS
#include "../guest/mandel.h"
#include "../guest/view.h"

// 和 Win95 用同一份收发代码, 把客机 IN 和 OUT 接到 ARM 实际使用的设备模型.
static EscapeRow device;
static bool pl;
static unsigned read_port(unsigned short port) {
    if(pl && port==0x4870) return 0x504c5257;
    unsigned v=device.in(port);
    device.prepare();
    return v;
}
static void write_port(unsigned short port,unsigned v) {
    device.out(port,v);
    device.prepare();
}
static int lstrcmpA(const char *a,const char *b) { return std::strcmp(a,b); }
#include "../guest/coop.h"

int main() {
    prepare_colors();
    static unsigned first_pass[HEIGHT][WIDTH];
    View first=centered(-3046,540,4);
    const View views[]={
        first,focus(first,WIDTH*3/4,HEIGHT/2,4),centered(-3046,540,3),
        centered(-7148,0,4),centered(-480,3540,4),home,focus(home,WIDTH/2,HEIGHT/2,1)
    };
    for(auto v:views) {
        unsigned expected=0;
        for(int pass=0;pass<2;pass++) {
            pl=pass;
            if(!connect_unit(pl ? "GenuineIntel" : "GeniuneAO486")) return 1;
            unsigned steps=0;
            write_port(0x487c,0);
            write_port(0x4874,scale[v.level]);
            for(unsigned i=0;i<HEIGHT;i++) {
                unsigned pixels[WIDTH];
                if(!row_pixels(pixels,i,&steps,v.left,v.top+int(i)*scale[v.level])) return 2;
                if(!pl) {
                    memcpy(first_pass[i],pixels,sizeof pixels);
                    continue;
                }
                if(memcmp(first_pass[i],pixels,sizeof pixels)) return 3;
                for(unsigned c:pixels) {
                    putchar(c>>16);
                    putchar((c>>8)&255);
                    putchar(c&255);
                }
            }
            if(!pl) expected=steps;
            else if(expected!=steps) return 4;
            if(pl) fprintf(stderr,"%d %d %d %u\n",v.left,v.top,scale[v.level],steps);
        }
    }
    return ferror(stdout)!=0;
}
