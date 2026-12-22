/* 同一个 Win95 程序交给 PL 和 TCG 跑. 不借助 486 专用测试端口, 只向 E9 发计时标记. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define W 512
#define H 128
#define FILE_BYTES (512*1024)
#define FILE_NAME "C:\\RACEDATA.BIN"
static char vendor[16], title[160], report[768];
static const char *const names[]={"Integer loop", "Memory", "Disk", "Graphics"};
static const char *const detail[]={"2,097,152 rounds", "1 MiB, reverse check", "512 KiB, flush + read", "RGB, 65,536 pixels"};
static DWORD ticks[4], pixels[W*H];
static int ok[4], done;
static BITMAPINFO info;
static OSVERSIONINFOA ver;

static void mark(const char *s) {
    for(;*s;s++) __asm__ volatile ("outb %0,$0xe9" : : "a"(*s) : "memory");
}

static int arithmetic(void) {
    DWORD x=0x20148610, n=2097152;
    __asm__ volatile ("1: roll $7,%0\n\txorl %1,%0\n\taddl $0x01048610,%0\n\tdecl %1\n\tjnz 1b"
                      : "+a"(x), "+c"(n) : : "cc");
    return x==0x65849721;
}

static DWORD pattern(DWORD i) { return (i*0x9e3779b9u) ^ (i>>1) ^ 0x70100486u; }
static int memory(volatile DWORD *p) {
    for(DWORD i=0;i<262144;i++) p[i]=pattern(i);
    for(DWORD i=262144;i;i--) if(p[i-1]!=pattern(i-1)) return 0;
    return 1;
}

static int disk(DWORD *p) {
    DWORD n=0;
    HANDLE h=CreateFileA(FILE_NAME,GENERIC_WRITE,0,NULL,CREATE_ALWAYS,
                         FILE_ATTRIBUTE_NORMAL | FILE_FLAG_WRITE_THROUGH,NULL);
    if(h==INVALID_HANDLE_VALUE) return 0;
    int pass=WriteFile(h,p,FILE_BYTES,&n,NULL) && n==FILE_BYTES && FlushFileBuffers(h);
    if(!CloseHandle(h) || !pass) return 0;
    h=CreateFileA(FILE_NAME,GENERIC_READ,0,NULL,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,NULL);
    if(h==INVALID_HANDLE_VALUE) return 0;
    DWORD *q=p+FILE_BYTES/4;
    pass=ReadFile(h,q,FILE_BYTES,&n,NULL) && n==FILE_BYTES;
    if(!CloseHandle(h) || !pass) return 0;
    for(DWORD i=0;i<FILE_BYTES/4;i++) if(q[i]!=pattern(i)) return 0;
    return 1;
}

/* 每个像素的 RGB 都不同. 别让一张只有 16 种颜色的壁纸冒充真彩色验收. */
static DWORD color(int x,int y) { return ((x>>1)<<16) | (y<<9) | ((x^(y*3))&255); }
static int draw(HDC dc) {
    return SetDIBitsToDevice(dc,20,54,W,H,0,0,0,H,pixels,&info,DIB_RGB_COLORS)==H;
}
static int graphics(HDC dc) {
    for(int i=0;i<3;i++) if(!draw(dc)) return 0;
    for(int y=1;y<H;y+=23) for(int x=1;x<W;x+=29) {
        DWORD c=color(x,y);
        if(GetPixel(dc,20+x,54+y)!=RGB(c>>16,(c>>8)&255,c&255)) return 0;
    }
    return 1;
}

static void label(HDC dc,int x,int y,const char *text) {
    TextOutA(dc,x,y,text,lstrlenA(text));
}
static void paint(HDC dc) {
    SetBkMode(dc,TRANSPARENT);
    SelectObject(dc,GetStockObject(ANSI_FIXED_FONT));
    SetTextColor(dc,RGB(10,47,82));
    label(dc,20,18,title);
    if(done) draw(dc);
    for(int i=0;i<4;i++) {
        char time[64];
        int y=204+i*28;
        SetTextColor(dc,RGB(10,47,82));
        label(dc,20,y,names[i]);
        label(dc,164,y,detail[i]);
        if(i>=done) continue;
        SetTextColor(dc,ok[i]?RGB(0,96,54):RGB(165,32,0));
        wsprintfA(time,"%5lu ms   %s",ticks[i],ok[i]?"PASS":"FAIL");
        label(dc,396,y,time);
    }
    SetTextColor(dc,RGB(60,60,60));
    label(dc,20,328,done?"Windows 95  /  Guest clock in ms  /  Esc to close":"Running on Windows 95...");
}
static LRESULT CALLBACK window(HWND w,UINT msg,WPARAM a,LPARAM b) {
    if(msg==WM_PAINT) {
        PAINTSTRUCT ps;
        HDC dc=BeginPaint(w,&ps);
        paint(dc);
        EndPaint(w,&ps);
        return 0;
    }
    if(msg==WM_KEYDOWN && (a==VK_ESCAPE || a==VK_RETURN)) { DestroyWindow(w); return 0; }
    if(msg==WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(w,msg,a,b);
}

void start(void) {
    mark("RACE START\r\n");
    DWORD leaf, *v=(DWORD *)(void *)vendor;
    __asm__ volatile ("cpuid":"=a"(leaf),"=b"(v[0]),"=d"(v[1]),"=c"(v[2]):"a"(0));
    __asm__ volatile ("cpuid":"=a"(leaf):"a"(1):"ebx","ecx","edx");
    MEMORYSTATUS mem;
    mem.dwLength=sizeof(mem);
    GlobalMemoryStatus(&mem);
    ver.dwOSVersionInfoSize=sizeof(ver);
    if(!GetVersionExA(&ver)) ExitProcess(1);
    int sx=GetSystemMetrics(SM_CXSCREEN), sy=GetSystemMetrics(SM_CYSCREEN);
    HINSTANCE h=GetModuleHandleA(NULL);
    WNDCLASSA cls={0};
    cls.lpfnWndProc=window;
    cls.hInstance=h;
    cls.lpszClassName="Z7Compare";
    cls.hCursor=LoadCursorA(NULL,IDC_ARROW);
    cls.hbrBackground=(HBRUSH)(COLOR_WINDOW+1);
    if(!RegisterClassA(&cls)) ExitProcess(2);
    DWORD style=WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX;
    RECT r={0,0,552,366};
    AdjustWindowRect(&r,style,FALSE);
    int width=r.right-r.left, height=r.bottom-r.top;
    HWND win=CreateWindowA(cls.lpszClassName,"Z7-Lite   /   486 system check",style,
        (sx-width)/2,(sy-height)/2,width,height,NULL,NULL,h,NULL);
    if(!win) ExitProcess(3);
    HDC dc=GetDC(win);
    int bits=GetDeviceCaps(dc,BITSPIXEL)*GetDeviceCaps(dc,PLANES);
    wsprintfA(title,"%s   /   %lu KiB   /   %d x %d   /   %d bpp",
              vendor,mem.dwTotalPhys/1024,sx,sy,bits);
    // 鼠标挪出采样区, 板外还要逐像素核对一遍.
    SetCursorPos(sx-64,sy-64);
    ShowWindow(win,SW_SHOW);
    UpdateWindow(win);
    info.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    info.bmiHeader.biWidth=W;
    info.bmiHeader.biHeight=H;
    info.bmiHeader.biPlanes=1;
    info.bmiHeader.biBitCount=32;
    for(int y=0;y<H;y++) for(int x=0;x<W;x++) pixels[(H-1-y)*W+x]=color(x,y);
    DWORD *p=VirtualAlloc(NULL,1048576,MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);
    const char *const stages[]={"RACE ALU\r\n","RACE MEMORY\r\n","RACE DISK\r\n","RACE RGB\r\n"};
    int pass=ver.dwPlatformId==VER_PLATFORM_WIN32_WINDOWS &&
             ver.dwMajorVersion==4 && !ver.dwMinorVersion && ((leaf>>8)&15)==4 && bits==32;
    for(int i=0;i<4;i++) {
        mark(stages[i]);
        DWORD start=GetTickCount();
        switch(i) {
            case 0: ok[i]=arithmetic(); break;
            case 1: ok[i]=p && memory(p); break;
            case 2: ok[i]=p && disk(p); break;
            case 3: ok[i]=graphics(dc); break;
        }
        ticks[i]=GetTickCount()-start;
        if(!ok[i]) pass=0;
    }
    mark("RACE END\r\n");
    done=4;
    InvalidateRect(win,NULL,TRUE);
    UpdateWindow(win);
    ReleaseDC(win,dc);
    if(p) VirtualFree(p,0,MEM_RELEASE);
    int n=wsprintfA(report,"RACE DATA %s %lu %lu %lu %d %d %d %lu %lu %lu %lu %d%d%d%d\r\n",
                    vendor,ver.dwBuildNumber&65535,(leaf>>8)&15,mem.dwTotalPhys/1024,sx,sy,bits,
                    ticks[0],ticks[1],ticks[2],ticks[3],ok[0],ok[1],ok[2],ok[3]);
    mark(report);
    HANDLE f=CreateFileA("C:\\RACELOG.TXT",GENERIC_WRITE,0,NULL,CREATE_ALWAYS,0,NULL);
    DWORD written=0;
    if(f==INVALID_HANDLE_VALUE) pass=0;
    else {
        if(!WriteFile(f,report,n,&written,NULL) || written!=(DWORD)n || !FlushFileBuffers(f)) pass=0;
        if(!CloseHandle(f)) pass=0;
    }
    mark(pass?"RACE PASS\r\n":"RACE FAIL\r\n");
    MSG event;
    while(GetMessageA(&event,NULL,0,0)>0) { TranslateMessage(&event); DispatchMessageA(&event); }
    ExitProcess(!pass);
}
