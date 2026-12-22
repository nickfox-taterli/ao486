#include <stdio.h>
#include "mandel.h"

// 在主机上先对照另一份实现, 标准输出只写按屏幕顺序排列的 RGB.
int main(void) {
    prepare_colors();
    unsigned steps=0;
    for(int y=0;y<HEIGHT;y++) {
        for(int x=0;x<WIDTH;x++) {
            unsigned c=mandel(x,y,&steps);
            putchar(c>>16);
            putchar((c>>8)&255);
            putchar(c&255);
        }
        if((y+1)%STRIP==0) fprintf(stderr,"%u\n",steps);
    }
    return ferror(stdout)!=0;
}
