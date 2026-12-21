/* 用 Windows 95 自带的接口验收整机. 不依赖新版本的 C 运行库. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#define RAM_BYTES (1024 * 1024)
#define DISK_BYTES (64 * 1024)

static OSVERSIONINFOA version;
static MEMORYSTATUS mem;
static char report[640];

static DWORD pattern(DWORD i) {
    return (i * 0x9e3779b9u) ^ (i >> 1) ^ 0x486a555au;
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
    const char *name = "C:\\PRXDATA.BIN";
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
    DWORD begin = GetTickCount();
    DWORD *p = VirtualAlloc(NULL, RAM_BYTES, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    BOOL ram = p && memory_test(p);
    DWORD elapsed = GetTickCount() - begin;
    BOOL disk = ram && disk_test(p);
    if (p) VirtualFree(p, 0, MEM_RELEASE);

    BOOL ok = os && ram && disk && version.dwPlatformId == VER_PLATFORM_WIN32_WINDOWS &&
              version.dwMajorVersion == 4 && version.dwMinorVersion == 0 &&
              lstrcmpA(vendor.text, "GeniuneAO486") == 0;
    DWORD n = wsprintfA(report,
        "Windows %lu.%02lu   build %lu\r\n"
        "CPUID   %s     RAM   %lu KiB\r\n\r\n"
        "1 MiB memory pattern    %s   (%lu ms)\r\n"
        "64 KiB file round trip     %s\r\n\r\n"
        "Result   %s\r\n",
        version.dwMajorVersion, version.dwMinorVersion, version.dwBuildNumber & 0xffff,
        vendor.text, mem.dwTotalPhys >> 10, ram ? "PASS" : "FAIL", elapsed,
        disk ? "PASS" : "FAIL", ok ? "PASS" : "FAIL");
    if (!write_file("C:\\PRXLOG.TXT", report, n, CREATE_ALWAYS)) {
        lstrcatA(report, "Cannot write C:\\PRXLOG.TXT\r\n");
        ok = FALSE;
    }
    MessageBoxA(NULL, report, "ao486   /   PRX100-D", MB_OK | (ok ? MB_ICONINFORMATION : MB_ICONERROR));
    ExitProcess(ok ? 0 : 1);
}
