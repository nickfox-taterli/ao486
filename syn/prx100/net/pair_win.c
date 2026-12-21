/* PRX100 上的 Win95 前端. 网卡由 Windows 自己驱动, 这里只用 Winsock 1.1. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winsock.h>
#include "service.h"

static HWND state, values, message, progress;
static char version[32];

/* 调试端口和串口共用一条记录队列. 不动网卡, 下载器也知道服务何时开始监听. */
static void console(const char *p) {
    for (; *p; ++p) __asm__ volatile ("outb %0,$0xe9" : : "a"(*p));
    __asm__ volatile ("outb %0,$0xe9" : : "a"((char)'\n'));
}

int describe(struct system_info *info) {
    MEMORYSTATUS mem;
    mem.dwLength=sizeof(mem);
    GlobalMemoryStatus(&mem);
    *info=(struct system_info){"Windows 95","i486",version,mem.dwTotalPhys/1024,GetTickCount()/1000};
    return 1;
}

void report(const char *result, uint32_t seed, const char *value) {
    char line[180];
    wsprintfA(line,"%s     %08X     %s",result,seed,value);
    console(line);
    SetWindowTextA(values,line);
    SetWindowTextA(message,result[0]=='E' ? "Check Z7 HTTP service" : "Verified on PRX100");
    wsprintfA(line,"Port tests   %u          64 KiB transfers   %u          Errors   %u",
              probes,blocks,failures);
    SetWindowTextA(progress,line);
}

int connect_peer(void) {
    SOCKET fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd==INVALID_SOCKET) return -1;
    struct sockaddr_in dst={0};
    dst.sin_family=AF_INET;
    dst.sin_addr.s_addr=inet_addr(PS);
    dst.sin_port=htons(8086);
    int n=4*1460;
    setsockopt(fd,SOL_SOCKET,SO_RCVBUF,(const char *)&n,sizeof(n));
    if (!connect(fd,(struct sockaddr *)&dst,sizeof(dst))) return (int)fd;
    closesocket(fd);
    return -1;
}

void close_peer(int fd) {
    closesocket(fd);
}

/* 网络收发放在另一个线程. 连接还没建立时也可以拖窗口, 看网络属性. */
static DWORD WINAPI worker(void *param) {
    (void)param;
    WSADATA data;
    char text[128];
    int error=WSAStartup(MAKEWORD(1,1),&data);
    if (error) goto fail;
    SOCKET server=socket(AF_INET,SOCK_STREAM,0);
    if (server==INVALID_SOCKET) goto network;
    struct sockaddr_in host={0};
    host.sin_family=AF_INET;
    host.sin_addr.s_addr=inet_addr(LOCAL);
    host.sin_port=htons(80);
    for (unsigned i=0;bind(server,(struct sockaddr *)&host,sizeof(host));i++) {
        if (i>=90 || WSAGetLastError()!=WSAEADDRNOTAVAIL) goto network;
        Sleep(500);
    }
    if (listen(server,5)) goto network;
    SetWindowTextA(state,"Online    /    " LOCAL " : 80    /    Winsock 1.1");
    console("PRX HTTP ready, Windows 95 " LOCAL ":80");
    for (;;) {
        struct sockaddr_in peer;
        int len=sizeof(peer);
        SOCKET fd=accept(server,(struct sockaddr *)&peer,&len);
        if (fd==INVALID_SOCKET) goto network;
        if (peer.sin_addr.s_addr==inet_addr(PS)) serve((int)fd);
        shutdown(fd,1);
        closesocket(fd);
    }
network:
    error=WSAGetLastError();
fail:
    wsprintfA(text,"Offline   /   Winsock error %d   /   Check " LOCAL,error);
    SetWindowTextA(state,text);
    wsprintfA(text,"PRX HTTP error, Winsock %d",error);
    console(text);
    return 1;
}

static LRESULT CALLBACK process(HWND win, UINT msg, WPARAM w, LPARAM l) {
    if (msg==WM_DESTROY) {
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcA(win,msg,w,l);
}

static HWND label(HWND parent, const char *text, int top, int height, int font, int flags) {
    HWND h=CreateWindowA("STATIC",text,WS_CHILD|WS_VISIBLE|SS_CENTER|SS_CENTERIMAGE|flags,
                         15,top,396,height,parent,0,GetModuleHandleA(NULL),0);
    SendMessageA(h,WM_SETFONT,(WPARAM)GetStockObject(font),TRUE);
    return h;
}

void start(void) {
    uint32_t leaf;
    __asm__ volatile ("cpuid" : "=a"(leaf), "=b"(cpu[0]), "=d"(cpu[1]), "=c"(cpu[2]) : "a"(0));
    __asm__ volatile ("cpuid" : "=a"(leaf) : "a"(1) : "ebx","ecx","edx");
    if (((leaf>>8)&15)!=4) ExitProcess(1);
    OSVERSIONINFOA os;
    os.dwOSVersionInfoSize=sizeof(os);
    GetVersionExA(&os);
    if (os.dwPlatformId!=VER_PLATFORM_WIN32_WINDOWS || os.dwMajorVersion!=4 || os.dwMinorVersion!=0)
        ExitProcess(1);
    wsprintfA(version,"%u.%02u.%u",os.dwMajorVersion,os.dwMinorVersion,os.dwBuildNumber&65535);
    WNDCLASSA wc={0};
    wc.lpfnWndProc=process;
    wc.hInstance=GetModuleHandleA(NULL);
    wc.hIcon=LoadIconA(NULL,IDI_APPLICATION);
    wc.hCursor=LoadCursorA(NULL,IDC_ARROW);
    wc.hbrBackground=(HBRUSH)(COLOR_BTNFACE+1);
    wc.lpszClassName="PRXPair";
    RegisterClassA(&wc);
    HWND win=CreateWindowA("PRXPair","ao486    /    PRX100    /    Ethernet to Z7-Lite",
        WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX,104,109,432,226,NULL,NULL,wc.hInstance,NULL);
    if (!win) ExitProcess(1);
    char title[128];
    wsprintfA(title,"%s      /      Windows 95   %s",(char *)cpu,version);
    label(win,title,10,23,SYSTEM_FONT,0);
    state=label(win,"Waiting for NE2000 and TCP/IP...",37,28,DEFAULT_GUI_FONT,SS_SUNKEN);
    values=label(win,"Waiting for a browser",76,22,ANSI_FIXED_FONT,0);
    message=label(win,"Peer   /   Z7-Lite   " PS " : 8086",102,23,SYSTEM_FONT,0);
    progress=label(win,"Port tests   0          64 KiB transfers   0          Errors   0",144,30,
                   DEFAULT_GUI_FONT,SS_SUNKEN);
    ShowWindow(win,SW_SHOWNORMAL);
    UpdateWindow(win);
    DWORD id;
    HANDLE th=CreateThread(NULL,0,worker,NULL,0,&id);
    if (!th) ExitProcess(1);
    CloseHandle(th);
    MSG msg;
    while (GetMessageA(&msg,NULL,0,0)>0) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    ExitProcess(0);
}
