/* 只用 Windows 95 自带的 Winsock 1.1 和图形接口. 所有响应都在 486 上生成. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winsock.h>
#include "exchange.h"
#include "request.h"

extern const unsigned char binary_index_html_start[], binary_index_html_end[];
static uint32_t data[16384], cpu[4], probes, blocks;
static char request_buf[4096], version[32];
static WSADATA wsa;
static HWND state, summary, progress, values, result;

static void send_all(SOCKET fd, const void *body, int n) {
    const char *p=body;
    while (n>0) {
        int len=send(fd,p,n,0);
        if (len<=0) return;
        n-=len;
        p+=len;
    }
}

static void reply(SOCKET fd, const char *status, const char *type, const void *body, int size) {
    /* 这里只有程序里的常量和整数, 不把请求头拼进回复里. */
    char hdr[256];
    int len=wsprintfA(hdr,"HTTP/1.0 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n"
                           "Connection: close\r\nCache-Control: no-store\r\n\r\n",status,type,size);
    send_all(fd,hdr,len);
    send_all(fd,body,size);
}

static void run_probe(SOCKET fd, uint32_t seed) {
    char buf[512];
    MEMORYSTATUS mem;
    mem.dwLength=sizeof(mem);
    GlobalMemoryStatus(&mem);
    Result r=exchange(seed);
    int n=wsprintfA(buf,PROBE_FORMAT,++probes,"Windows 95","i486",(char *)cpu,version,
                    mem.dwTotalPhys/1024,GetTickCount()/1000,seed,r.value,r.count,r.ms,
                    r.ok ? "true" : "false");
    reply(fd,"200 OK","application/json",buf,n);
    wsprintfA(buf,"OUT   %08X           IN    %08X",seed,r.value);
    SetWindowTextA(values,buf);
    wsprintfA(buf,"%s     %u port exchanges in %u ms",r.ok ? "PASS" : "FAIL",r.count,r.ms);
    SetWindowTextA(result,buf);
}

static void serve(SOCKET fd) {
    int n=0;
    while (n<(int)sizeof(request_buf)-1) {
        fd_set reads;
        FD_ZERO(&reads);
        FD_SET(fd,&reads);
        struct timeval t={3,0};
        if (select(0,&reads,NULL,NULL,&t)<=0) return;
        int len=recv(fd,request_buf+n,sizeof(request_buf)-1-n,0);
        if (len<=0) return;
        n+=len;
        request_buf[n]=0;
        int end=0;
        for (int i=0;i<=n-4;i++) if (begins(request_buf+i,"\r\n\r\n")) { end=1; break; }
        if (end) break;
    }
    char buf[160];
    uint32_t seed;
    switch (request(request_buf,&seed)) {
    case HOME:
        reply(fd,"200 OK","text/html; charset=utf-8",binary_index_html_start,
              binary_index_html_end-binary_index_html_start);
        break;
    case ICON:
        reply(fd,"204 No Content","image/x-icon","",0);
        break;
    case PROBE:
        run_probe(fd,seed);
        break;
    case BLOCK:
        fill_block(data,seed);
        reply(fd,"200 OK","application/octet-stream",data,sizeof(data));
        ++blocks;
        break;
    default:
        reply(fd,"404 Not Found","text/plain","Not found\n",10);
    }
    wsprintfA(buf,"Port tests   %u           64 KiB transfers   %u",probes,blocks);
    SetWindowTextA(progress,buf);
}

/* 网络线程可能阻塞在 accept, 窗口线程仍然能响应移动和关闭. */
static DWORD WINAPI worker(void *unused) {
    (void)unused;
    char status[160];
    int rc=WSAStartup(MAKEWORD(1,1),&wsa);
    if (rc) goto fail;
    SOCKET fd=socket(AF_INET,SOCK_STREAM,0);
    if (fd==INVALID_SOCKET) goto socket_error;
    struct sockaddr_in addr={0};
    addr.sin_family=AF_INET;
    addr.sin_addr.s_addr=inet_addr("10.0.2.15");
    addr.sin_port=htons(80);
    for (unsigned i=0;bind(fd,(struct sockaddr *)&addr,sizeof(addr));i++) {
        if (i>=120 || WSAGetLastError()!=WSAEADDRNOTAVAIL) goto socket_error;
        Sleep(500);
    }
    if (listen(fd,5)) goto socket_error;
    SetWindowTextA(state,"Online    /    10.0.2.15 : 80    /    Winsock 1.1");
    write_port(0x4860,0x48545450);
    for (;;) {
        SOCKET client=accept(fd,NULL,NULL);
        if (client==INVALID_SOCKET) goto socket_error;
        serve(client);
        shutdown(client,1);
        closesocket(client);
    }
socket_error:
    rc=WSAGetLastError();
fail:
    wsprintfA(status,"Offline    /    Winsock error %d",rc);
    SetWindowTextA(state,status);
    write_port(0x4860,0);
    return 1;
}

static LRESULT CALLBACK process(HWND window, UINT msg, WPARAM w, LPARAM l) {
    if (msg==WM_DESTROY) {
        write_port(0x4860,0);
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcA(window,msg,w,l);
}

static HWND label(HWND parent, const char *text, int top, int height, int font, int flags) {
    HWND h=CreateWindowA("STATIC",text,WS_CHILD|WS_VISIBLE|SS_CENTER|SS_CENTERIMAGE|flags,
                         14,top,366,height,parent,0,GetModuleHandleA(NULL),0);
    SendMessageA(h,WM_SETFONT,(WPARAM)GetStockObject(font),TRUE);
    return h;
}

void start(void) {
    uint32_t leaf;
    __asm__ volatile ("cpuid" : "=a"(leaf), "=b"(cpu[0]), "=d"(cpu[1]), "=c"(cpu[2]) : "a"(0));
    __asm__ volatile ("cpuid" : "=a"(leaf) : "a"(1) : "ebx","ecx","edx");
    if (((leaf>>8)&15)!=4 || read_port(0x4860)!=0x3031375au) {
        MessageBoxA(NULL,"Requires Z7-Lite 486 ports.","Z7 Web",MB_ICONERROR);
        ExitProcess(1);
    }
    OSVERSIONINFOA os;
    os.dwOSVersionInfoSize=sizeof(os);
    GetVersionExA(&os);
    wsprintfA(version,"%u.%02u.%u",os.dwMajorVersion,os.dwMinorVersion,os.dwBuildNumber&65535);
    WNDCLASSA wc={0};
    wc.lpfnWndProc=process;
    wc.hInstance=GetModuleHandleA(NULL);
    wc.hIcon=LoadIconA(NULL,IDI_APPLICATION);
    wc.hCursor=LoadCursorA(NULL,IDC_ARROW);
    wc.hbrBackground=(HBRUSH)(COLOR_BTNFACE+1);
    wc.lpszClassName="Z7Web";
    RegisterClassA(&wc);
    const char *caption=lstrcmpA((char *)cpu,"GenuineIntel") ?
        "Z7-Lite    /    PL ao486 + ARM    /    HTTP" : "Z7-Lite    /    A9 TCG + PL    /    HTTP";
    HWND win=CreateWindowA("Z7Web",caption,
        WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX,119,112,400,220,NULL,NULL,wc.hInstance,NULL);
    if (!win) ExitProcess(1);
    char title[128];
    wsprintfA(title,"%s      /      Windows 95   %s",(char *)cpu,version);
    summary=label(win,title,10,23,SYSTEM_FONT,0);
    state=label(win,"Waiting for NE2000 and TCP/IP...",37,28,DEFAULT_GUI_FONT,SS_SUNKEN);
    values=label(win,"Waiting for a browser",76,22,ANSI_FIXED_FONT,0);
    result=label(win,"",100,23,SYSTEM_FONT,0);
    progress=label(win,"Port tests   0           64 KiB transfers   0",140,30,DEFAULT_GUI_FONT,SS_SUNKEN);
    ShowWindow(win,SW_SHOWNORMAL);
    UpdateWindow(win);
    // Win95 要有地方写回线程号. 把最后一个参数留空会直接创建失败.
    DWORD thread_id;
    HANDLE th=CreateThread(NULL,0,worker,NULL,0,&thread_id);
    if (th) CloseHandle(th);
    else {
        wsprintfA(title,"Cannot start the network thread, error %u",GetLastError());
        SetWindowTextA(state,title);
    }
    MSG msg;
    while (GetMessageA(&msg,NULL,0,0)>0) {
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    ExitProcess(0);
}
