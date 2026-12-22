#pragma once

// Win95 的纯 486 版和 A9 共用这段 C, PL 在 escape_row.v 里也每 32 步换检查点.
// 起点都是带 12 位小数的有符号 16 位数. 低 12 位交回模方等级, 高位是上色用的步数.
static inline unsigned orbit(int a,int b,unsigned *work) {
    int x=0,y=0;
    unsigned n=0;
    while(n<768) {
        int sx=x,sy=y;
        unsigned end=n+32;
        do {
            // 刚越界时的模方可能到 2 的 31 次方. 只有半径不超过 2 才继续乘.
            unsigned xx=(unsigned)x*x,yy=(unsigned)y*y;
            unsigned radius=xx+yy;
            if(radius>67108864) {
                unsigned q=radius>>18;
                if(work) *work+=n;
                return (n<<12) | (q>4095 ? 4095 : q);
            }
            y=((x*y)>>11)+b;
            x=(((int)xx-(int)yy)>>12)+a;
            ++n;
            // 坐标的每一位都相同才提前结束. 从这里走下去一定会重复, 按跑满 768 步上色.
            if(x==sx && y==sy) {
                if(work) *work+=n;
                return 768u<<12;
            }
        } while(n<end);
    }
    if(work) *work+=n;
    return 768u<<12;
}
