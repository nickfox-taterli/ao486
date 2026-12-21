/* 用 Windows 95 自带的接口验收整机. 不依赖新版本的 C 运行库. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define RAM_BYTES (1024 * 1024)
#define DISK_BYTES (64 * 1024)

static OSVERSIONINFOA version;
static MEMORYSTATUS mem;
static char report[640];

#ifdef AO486_Z7
#define DATA_NAME "C:\\Z7DATA.BIN"
#define LOG_NAME "C:\\Z7LOG.TXT"
#define TITLE "ao486   /   Z7-Lite   /   PL + PS"
#define SEED 0x7a37b1a5u

static DWORD input_port(WORD port) {
    DWORD result;
    __asm__ volatile("inl %1,%0" : "=a"(result) : "d"(port));
    return result;
}

static BOOL test_link(void) {
    /* PL 跑 IN 和 OUT, PS 旋转并加上一个常数. 另读一次计数, 确认每笔都到了 ARM. */
    if (input_port(0x4860) != 0x3031375a) return FALSE;
    DWORD before = input_port(0x486c);
    for (DWORD i = 0; i < 1024; ++i) {
        DWORD v = i * 1777u + 0x98760000u;
        __asm__ volatile("outl %0,%1" : : "a"(v), "d"((WORD)0x4864));
        if (input_port(0x4864) != ((v << 7) | (v >> 25)) + 0x01048610u) return FALSE;
    }
    return input_port(0x486c) - before == 1024;
}
#else
#define DATA_NAME "C:\\PRXDATA.BIN"
#define LOG_NAME "C:\\PRXLOG.TXT"
#define TITLE "ao486   /   PRX100-D"
#define SEED 0x486a555au
#endif

/* 启动组可以自己跑. 现场报告走 E9h 调试口, 关机后再跟盘上的内容对照. */
static void debug_text(const char *p) {
    for (; *p; ++p) __asm__ volatile ("outb %0,$0xe9" : : "a"(*p));
}

static DWORD pattern(DWORD i) {
    return (i * 0x9e3779b9u) ^ (i >> 1) ^ SEED;
}

static BOOL memory_test(volatile DWORD *p) {
    /* 写满后倒着读, 不让刚写入的缓存掩盖地址重叠. */
    for (DWORD i = 0; i < RAM_BYTES/4; i++)
        p[i] = pattern(i);
    for (DWORD i = RAM_BYTES/4; i != 0; i--)
        if (p[i-1] != pattern(i-1)) return FALSE;
    return TRUE;
}

static BOOL write_file(const char *name, const void *data, DWORD length, DWORD mode) {
    DWORD count = 0;
    HANDLE file = CreateFileA(name, GENERIC_WRITE, 0, NULL, mode, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return FALSE;
    BOOL ok = WriteFile(file, data, length, &count, NULL) && count == length && FlushFileBuffers(file);
    return CloseHandle(file) && ok;
}

static BOOL disk_test(DWORD *p) {
    /* 关掉句柄再读到另一块内存里. 保留测试文件, 关机后还能在主机端逐字节核对. */
    const char *name = DATA_NAME;
    if (!write_file(name, p, DISK_BYTES, CREATE_ALWAYS)) return FALSE;
    DWORD count = 0;
    HANDLE file = CreateFileA(name, GENERIC_READ, 0, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return FALSE;
    DWORD *out = p + DISK_BYTES/4;
    BOOL ok = ReadFile(file, out, DISK_BYTES, &count, NULL) && count == DISK_BYTES;
    if (!CloseHandle(file) || !ok) return FALSE;
    for (DWORD i = 0; i < DISK_BYTES/4; i++)
        if (out[i] != pattern(i)) return FALSE;
    return TRUE;
}

void start(void) {
    /* 直接让板上的 x86 执行 CPUID, Windows 的 API 另外报告系统版本和物理内存. */
    union {DWORD word[4]; char text[16];} vendor;
    DWORD leaf;
    __asm__ volatile("cpuid" : "=a"(leaf), "=b"(vendor.word[0]), "=d"(vendor.word[1]),
                     "=c"(vendor.word[2]) : "a"(0));
    vendor.word[3] = 0;
    version.dwOSVersionInfoSize = sizeof(version);
    BOOL os = GetVersionExA(&version);
    mem.dwLength = sizeof(mem);
    GlobalMemoryStatus(&mem);
#ifdef AO486_Z7
    debug_text("Z7TEST BEGIN\r\n");
    BOOL link = test_link();
    DWORD start_ms = input_port(0x4868);
#else
    debug_text("PRXTEST BEGIN\r\n");
#endif
    DWORD begin = GetTickCount();
    DWORD *p = VirtualAlloc(NULL, RAM_BYTES, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    BOOL ram = p && memory_test(p);
    DWORD elapsed = GetTickCount() - begin;
#ifdef AO486_Z7
    DWORD wall_ms = input_port(0x4868) - start_ms;
#endif
    BOOL disk = ram && disk_test(p);
    if (p) VirtualFree(p, 0, MEM_RELEASE);

    BOOL ok = os && ram && disk && version.dwPlatformId == VER_PLATFORM_WIN32_WINDOWS &&
              version.dwMajorVersion == 4 && version.dwMinorVersion == 0 &&
              lstrcmpA(vendor.text, "GeniuneAO486") == 0;
#ifdef AO486_Z7
    ok = ok && link;
#endif
    DWORD n = wsprintfA(report,
        "Windows %lu.%02lu   build %lu\r\n"
        "CPUID   %s     RAM   %lu KiB\r\n\r\n"
        "1 MiB memory pattern    %s   (%lu ms)\r\n"
        "64 KiB file round trip     %s\r\n\r\n"
#ifdef AO486_Z7
        "ARM clock   %lu ms    1024 PL-PS I/O tests   %s\r\n\r\n"
#endif
        "Result   %s\r\n",
        version.dwMajorVersion, version.dwMinorVersion, version.dwBuildNumber & 0xffff,
        vendor.text, mem.dwTotalPhys >> 10, ram ? "PASS" : "FAIL", elapsed,
        disk ? "PASS" : "FAIL",
#ifdef AO486_Z7
        wall_ms, link ? "PASS" : "FAIL",
#endif
        ok ? "PASS" : "FAIL");
    if (!write_file(LOG_NAME, report, n, CREATE_ALWAYS)) {
        lstrcatA(report, "Cannot write " LOG_NAME "\r\n");
        ok = FALSE;
    }
    debug_text(report);
#ifdef AO486_Z7
    debug_text(ok ? "Z7TEST PASS\r\n" : "Z7TEST FAIL\r\n");
#else
    debug_text(ok ? "PRXTEST PASS\r\n" : "PRXTEST FAIL\r\n");
#endif
    MessageBoxA(NULL, report, TITLE, MB_OK | (ok ? MB_ICONINFORMATION : MB_ICONERROR));
    ExitProcess(ok ? 0 : 1);
}
