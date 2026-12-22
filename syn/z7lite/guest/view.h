#pragma once

// 第一个窗口和计时画面共用 12 位小数坐标. 最后一级每个像素正好走一个刻度.
struct View {
    int left,top,level;
};
static const int scale[]={22,11,5,2,1};
static const struct View home={-9589,-4213,0};

static int constrain(int value,int low,int high) {
    return value<low ? low : value>high ? high : value;
}

static struct View centered(int real,int imag,int level) {
    int step=scale[level];
    struct View v={
        constrain(real-WIDTH/2*step,home.left,home.left+(WIDTH-1)*(scale[0]-step)),
        constrain(imag-HEIGHT/2*step,home.top,home.top+(HEIGHT-1)*(scale[0]-step)),
        level
    };
    return v;
}

static struct View focus(struct View current,int x,int y,int next) {
    int step=scale[current.level];
    return centered(current.left+x*step,current.top+y*step,next);
}
