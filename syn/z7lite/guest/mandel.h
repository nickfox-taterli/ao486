#pragma once

// 让 486SX 和 A9 做完全相同的整数运算. 小数占 12 位, 逃出半径 2 就停止.
// 最后一步的模不超过 4 + 2.6, 平方和仍在有符号 32 位的范围里.
#define WIDTH 640
#define HEIGHT 384
#define STRIP 16
#define LIMIT 768

static unsigned shade(unsigned t) {
    static const unsigned char color[8][3] = {
        {19,25,65}, {33,72,143}, {14,145,171}, {110,224,212},
        {255,242,176}, {255,153,80}, {174,54,90}, {83,37,121}
    };
    unsigned a=(t>>5)&7, b=(a+1)&7, part=t&31, rgb=0;
    for(int i=0;i<3;i++) {
        unsigned c=color[a][i]*(32-part)+color[b][i]*part;
        rgb=(rgb<<8)+(c>>5);
    }
    return rgb;
}

// 颜色绕一圈是 8 * 32 档. 把调色和整数除法挪到第一次绘图里, 两个程序都把建表算进时间.
static unsigned palette[256];
static unsigned char fractions[4096];

static void prepare_colors(void) {
    for(unsigned i=0;i<256;i++) palette[i]=shade(i);
    for(unsigned q=256;q<4096;q++) {
        unsigned f=(q-256)*20/(q+224);
        fractions[q]=(unsigned char)(f>15 ? 15 : f);
    }
}

static unsigned color_at(unsigned n,unsigned q) {
    return palette[((n<<4)-fractions[q])&255];
}

#ifndef Z7_COOP
#ifndef Z7_DENSE
#include "../ps/orbit.h"
#endif
// 走完一个像素才累计步数. 用越过边界的距离在两档颜色之间插值.
static unsigned mandel(int col,int row,unsigned *steps) {
    int a=11*(2*col-WIDTH+1)-2560, b=11*(2*row-HEIGHT+1);
#ifdef Z7_DENSE
    int x=0, y=0;
    for(unsigned n=0;n<LIMIT;n++) {
        int xx=x*x, yy=y*y;
        if(xx+yy>4*4096*4096) {
            unsigned q=(unsigned)(xx+yy)>>18;
            *steps+=n;
            return color_at(n,q);
        }
        y=((x*y)>>11)+b;
        x=((xx-yy)>>12)+a;
    }
    *steps+=LIMIT;
    return 0x091627;
#else
    unsigned point=orbit(a,b,0),n=point>>12;
    *steps+=n;
    return n==LIMIT ? 0x091627 : color_at(n,point&4095);
#endif
}
#endif
