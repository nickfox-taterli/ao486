#pragma once

// 分数已经交卷才允许挪动视口. 一次算一条, 每条之间仍能接收键鼠或关窗口.
static struct View view,previous[4];
static unsigned count;
static DWORD began;
static int editable,painting;

static void redraw(HWND win,struct View next) {
    view=next;
    painting=1;
    completed=0;
    count=0;
    write_port(0x487c,0);
    write_port(0x4874,scale[view.level]);
    began=GetTickCount();
    lstrcpyA(status,"Drawing...");
    InvalidateRect(win,NULL,TRUE);
}

static int navigate(HWND win,UINT msg,WPARAM a,LPARAM b) {
    int level=view.level;
    if(msg==WM_LBUTTONDOWN || (msg==WM_KEYDOWN && a==VK_RETURN)) {
        int x=msg==WM_LBUTTONDOWN ? (int)LOWORD(b)-16 : WIDTH/2;
        int y=msg==WM_LBUTTONDOWN ? (int)HIWORD(b)-48 : HEIGHT/2;
        if(x>=0 && x<WIDTH && y>=0 && y<HEIGHT) {
            if(level<4) previous[level++]=view;
            redraw(win,focus(view,x,y,level));
        }
        return 1;
    }
    if(msg==WM_RBUTTONDOWN || (msg==WM_KEYDOWN && a==VK_BACK)) {
        if(level) redraw(win,previous[level-1]);
        return 1;
    }
    if(msg!=WM_KEYDOWN) return 0;
    if(a==VK_HOME) redraw(win,home);
    else if(a>='1' && a<='3') {
        // 三个位置分别在主瓣左侧, 实轴上的小岛和上方的细枝.
        int real=a=='1' ? -3046 : a=='2' ? -7148 : -480;
        int imag=a=='1' ? 540 : a=='2' ? 0 : 3540;
        previous[0]=home;
        for(int j=1;j<4;j++) previous[j]=centered(real,imag,j);
        redraw(win,centered(real,imag,4));
    } else if(a==VK_LEFT || a==VK_RIGHT || a==VK_UP || a==VK_DOWN) {
        int x=WIDTH/2+((a==VK_RIGHT)-(a==VK_LEFT))*(WIDTH/4);
        int y=HEIGHT/2+((a==VK_DOWN)-(a==VK_UP))*(HEIGHT/4);
        if(level) redraw(win,focus(view,x,y,level));
    } else return 0;
    return 1;
}

static void advance(HWND win) {
    int step=scale[view.level],tile=completed;
    int pass=1;
    for(int y=0;y<STRIP;y++) {
        int row=tile*STRIP+y;
        if(!row_pixels(&pixels[tile][(STRIP-1-y)*WIDTH],row,&count,
                       view.left,view.top+row*step)) {
            pass=0;
            break;
        }
    }
    HDC dc=GetDC(win);
    if(pass) {
        completed++;
        pass=draw(dc,tile);
    }
    DWORD ms=GetTickCount()-began;
    painting=pass && completed<HEIGHT/STRIP;
    wsprintfA(status,"Step %2d    %3d / 384 rows    %9u iterations    %7lu ms    %-10s",
              step,completed*STRIP,count,ms,pass ? (painting ? "Drawing..." : "Ready") : "FAIL");
    label(dc,HEIGHT+64,status);
    ReleaseDC(win,dc);
    if(!painting) {
        // 交互记录单放, 不覆盖第一次的计时和设备回执.
        wsprintfA(line,"VIEW %s %d %d %d %u %lu %s\r\n",
                  unit,view.left,view.top,step,count,ms,pass?"OK":"FAIL");
        mark(line);
    }
}
