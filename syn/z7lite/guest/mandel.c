/* Win95 上用同一个 486 程序算图. 每画完一条就把行号, 累计步数和客机毫秒数交给 A9. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include "mandel.h"
#ifdef Z7_COOP
#include "coop.h"
#include "view.h"
#endif

static BITMAPINFO info;
static OSVERSIONINFOA ver;
static char title[128],status[128],line[256];
static unsigned pixels[HEIGHT/STRIP][WIDTH*STRIP];
static int completed;

static void mark(const char *s) {
    for(;*s;s++) __asm__ volatile ("outb %0,$0xe9" : : "a"(*s) : "memory");
}

static int draw(HDC dc,int tile) {
    return SetDIBitsToDevice(dc,16,48+tile*STRIP,WIDTH,STRIP,0,0,0,STRIP,
                             pixels[tile],&info,DIB_RGB_COLORS)==STRIP;
}

static void label(HDC dc,int y,const char *s) {
    SelectObject(dc,GetStockObject(ANSI_FIXED_FONT));
    SetBkColor(dc,RGB(255,255,255));
    SetTextColor(dc,RGB(12,53,82));
    TextOutA(dc,16,y,s,lstrlenA(s));
}

#ifdef Z7_COOP
#include "explore.h"
#endif

static LRESULT CALLBACK window(HWND w,UINT msg,WPARAM a,LPARAM b) {
    if(msg==WM_PAINT) {
        PAINTSTRUCT ps;
        HDC dc=BeginPaint(w,&ps);
        label(dc,16,title);
        for(int i=0;i<completed;i++) draw(dc,i);
        label(dc,HEIGHT+64,status);
#ifdef Z7_COOP
        label(dc,HEIGHT+82,"Zoom with click or Enter   Back with right click   Arrows to pan   1-3   Home");
#endif
        EndPaint(w,&ps);
        return 0;
    }
#ifdef Z7_COOP
    if(editable && navigate(w,msg,a,b)) return 0;
#endif
    if(msg==WM_KEYDOWN && a==VK_ESCAPE) { DestroyWindow(w); return 0; }
    if(msg==WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(w,msg,a,b);
}

static int render(HWND win) {
    HDC dc=GetDC(win);
    unsigned steps=0;
    int pass=GetDeviceCaps(dc,BITSPIXEL)*GetDeviceCaps(dc,PLANES)==32;
    info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    info.bmiHeader.biWidth=WIDTH;
    info.bmiHeader.biHeight=STRIP;
    info.bmiHeader.biPlanes=1;
    info.bmiHeader.biBitCount=32;
    mark("RACE DRAW\r\n");
    DWORD start=GetTickCount();
    prepare_colors();
    for(int i=0;i<HEIGHT/STRIP;i++) {
        // 每条单独存成从下向上的 DIB. 窗口重新显示时不用再算一遍.
        for(int y=0;y<STRIP;y++)
#ifdef Z7_COOP
            if(!row_pixels(&pixels[i][(STRIP-1-y)*WIDTH],i*STRIP+y,&steps,
                           home.left,home.top+(i*STRIP+y)*scale[0])) {
                ReleaseDC(win,dc);
                return 0;
            }
#else
            for(int x=0;x<WIDTH;x++)
                pixels[i][(STRIP-1-y)*WIDTH+x]=mandel(x,i*STRIP+y,&steps);
#endif
        completed=i+1;
        if(!draw(dc,i)) pass=0;
        unsigned c=pixels[i][0];
        if(GetPixel(dc,16,47+completed*STRIP)!=RGB(c>>16,(c>>8)&255,c&255)) pass=0;
        DWORD ms=GetTickCount()-start;
        wsprintfA(line,"RACE ROW%d %u %lu\r\n",completed*STRIP,steps,ms);
        mark(line);
        wsprintfA(status,"%3d / 384 rows     %8u iterations     %6lu ms     %-10s",
                  completed*STRIP,steps,ms,completed*STRIP==HEIGHT ?
                  (pass && steps==41523655 ? "PASS" : "FAIL") : "Drawing...");
        label(dc,HEIGHT+64,status);
    }
#ifdef Z7_COOP
    wsprintfA(line,"COOP %s %u %u\r\n",unit,read_port(0x4874),read_port(0x487c));
    mark(line);
#endif
    ReleaseDC(win,dc);
    return pass && steps==41523655;
}

void start(void) {
    mark("RACE START\r\n");
    DWORD leaf;
    union { DWORD v[4]; char text[16]; } vendor;
    vendor.v[3]=0;
    __asm__ volatile ("cpuid":"=a"(leaf),"=b"(vendor.v[0]),"=d"(vendor.v[1]),"=c"(vendor.v[2]):"a"(0));
    __asm__ volatile ("cpuid":"=a"(leaf):"a"(1):"ebx","ecx","edx");
    MEMORYSTATUS mem;
    mem.dwLength=sizeof(mem);
    GlobalMemoryStatus(&mem);
    ver.dwOSVersionInfoSize=sizeof(ver);
    if(!GetVersionExA(&ver)) ExitProcess(1);
    int sx=GetSystemMetrics(SM_CXSCREEN),sy=GetSystemMetrics(SM_CYSCREEN);
    HINSTANCE h=GetModuleHandleA(NULL);
    WNDCLASSA cls={0};
    cls.lpfnWndProc=window;
    cls.hInstance=h;
    cls.lpszClassName="Z7Mandel";
    cls.hCursor=LoadCursorA(NULL,IDC_ARROW);
    cls.hbrBackground=GetStockObject(WHITE_BRUSH);
    if(!RegisterClassA(&cls)) ExitProcess(2);
    DWORD style=WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX;
    RECT r={0,0,WIDTH+32,HEIGHT+100};
    AdjustWindowRect(&r,style,FALSE);
    int width=r.right-r.left,height=r.bottom-r.top;
    HWND win=CreateWindowExA(WS_EX_TOPMOST,cls.lpszClassName,"Z7-Lite   /   Mandelbrot",
        style,(sx-width)/2,(sy-height)/2,width,height,NULL,NULL,h,NULL);
    if(!win) ExitProcess(3);
#ifdef Z7_COOP
    if(!connect_unit(vendor.text)) {
        mark("RACE FAIL\r\n");
        ExitProcess(4);
    }
    wsprintfA(title,"%s    /    Windows 95    /    640 x 384    /    %s assist",vendor.text,unit);
#elif defined(Z7_DENSE)
    wsprintfA(title,"%s    /    Windows 95    /    640 x 384    /    12-bit fraction",vendor.text);
#else
    mark("ORBIT 32\r\n");
    wsprintfA(title,"%s    /    Windows 95    /    640 x 384    /    32-step checkpoints",vendor.text);
#endif
    SetCursorPos(sx-64,sy-64);
    ShowWindow(win,SW_SHOW);
    UpdateWindow(win);
    int pass=render(win);
    POINT p={16,48};
    if(!ClientToScreen(win,&p)) pass=0;
    if(ver.dwPlatformId!=VER_PLATFORM_WIN32_WINDOWS || ver.dwMajorVersion!=4 ||
       ver.dwMinorVersion!=0 || sx!=1024 || sy!=768) pass=0;
    wsprintfA(line,"RACE DATA %s %lu %lu %lu %d %d %d %d\r\n",
              vendor.text,ver.dwBuildNumber&65535,(leaf>>8)&15,mem.dwTotalPhys/1024,sx,sy,p.x,p.y);
    mark(line);
    mark(pass?"RACE PASS\r\n":"RACE FAIL\r\n");
    MSG event;
#ifdef Z7_COOP
    view=home;
    editable=pass;
    for(;;) {
        if(painting && !IsIconic(win) && !PeekMessageA(&event,NULL,0,0,PM_NOREMOVE)) {
            advance(win);
            continue;
        }
        if(GetMessageA(&event,NULL,0,0)<=0) break;
        TranslateMessage(&event);
        DispatchMessageA(&event);
    }
#else
    while(GetMessageA(&event,NULL,0,0)>0) { TranslateMessage(&event); DispatchMessageA(&event); }
#endif
    ExitProcess(!pass);
}
